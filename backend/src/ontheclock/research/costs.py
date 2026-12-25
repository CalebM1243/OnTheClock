"""What model calls cost, and a ledger that will not let a run spend past its cap.

**Prices** are list prices in US dollars, read from the provider's pricing page on the
date in :data:`LIST_PRICES`. They change; a price list is data handed to a run, and the
date travels with it into every report.

**The cap is enforced before money is spent, not after.** Every call first *reserves*
the most it could cost: its limits (input tokens it may send, output tokens it may
get, searches it may make) at the price list's rates. A call whose reservation does not
fit in what is left is never made. When the reply comes back, the reservation is
replaced by what the call really cost. So with calls that stay inside their limits the
total can never pass the cap, however many run at once.

Two cases need care, and both err towards stopping:

* A call whose cost is **unknown** (it timed out, the connection dropped, the run was
  cancelled mid-call) is charged its whole reservation. The provider may have billed
  it.
* A reply that reports **more usage than the call's limits** allowed is charged in
  full, and the overrun is returned to the caller, which stops the run. Limits are
  requests to the provider (``max_tokens``, a search count); this is the check that
  they held.

The ledger counts what this code believes was spent. The provider's own usage page is
the bill. A spend limit set on the provider's side is the last line of defence and
this is not a replacement for one.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from types import MappingProxyType

MTOK = Decimal(1_000_000)
ZERO = Decimal(0)
CENT = Decimal("0.01")


@dataclass(frozen=True)
class Usage:
    """What one call used, or the most it may use."""

    input_tokens: int = 0
    output_tokens: int = 0
    searches: int = 0

    def __post_init__(self) -> None:
        for name in ("input_tokens", "output_tokens", "searches"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a whole number >= 0")

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.searches + other.searches,
        )

    def within(self, limits: Usage) -> bool:
        return (
            self.input_tokens <= limits.input_tokens
            and self.output_tokens <= limits.output_tokens
            and self.searches <= limits.searches
        )


@dataclass(frozen=True)
class LongPrompt:
    """Dollars per million tokens for a request whose prompt is over ``over`` tokens."""

    over: int
    input: Decimal
    output: Decimal

    def __post_init__(self) -> None:
        if self.over < 0:
            raise ValueError("the long-prompt threshold must be >= 0")


@dataclass(frozen=True)
class ModelPrice:
    """Dollars per million tokens. Some models charge a long prompt more: the whole
    request then pays the ``long_prompt`` rates."""

    input: Decimal
    output: Decimal
    long_prompt: LongPrompt | None = None

    def __post_init__(self) -> None:
        if self.input < 0 or self.output < 0:
            raise ValueError("prices must be >= 0")
        long = self.long_prompt
        if long is not None and (long.input < self.input or long.output < self.output):
            # The ceiling of a call relies on this: more input never costs less.
            raise ValueError("long-prompt prices must not be below the standard ones")

    def tokens(self, usage: Usage) -> Decimal:
        """The token part of a call's cost.

        A call that searches reads its prompt several times over, and the usage it
        reports is the sum. Whether any single read was over the threshold cannot be
        told from that sum, so a sum over the threshold pays the long rates. That can
        overstate the cost; it never understates it.
        """
        long = self.long_prompt
        if long is not None and usage.input_tokens > long.over:
            rate_in, rate_out = long.input, long.output
        else:
            rate_in, rate_out = self.input, self.output
        return (rate_in * usage.input_tokens + rate_out * usage.output_tokens) / MTOK

    def likely_tokens(self, usage: Usage) -> Decimal:
        """The token part of a call's cost as the provider most likely billed it.

        For a call that did not search this is :meth:`tokens`. For one that did, the
        long rates are charged only if its largest single read was probably over the
        threshold: the reads grow as results come in, so the last is taken as twice
        the average of ``searches + 1`` reads. This is an estimate, for telling a
        person what to expect; the cap never rests on it. It was right for the one
        day it could be checked against the provider's own figure (2026-12-11: two
        searching calls of 106K and 155K summed input, billed at the standard rate).
        """
        long = self.long_prompt
        if long is None or usage.searches == 0:
            return self.tokens(usage)
        largest_read = 2 * usage.input_tokens / (usage.searches + 1)
        if largest_read > long.over:
            return self.tokens(usage)
        return (self.input * usage.input_tokens + self.output * usage.output_tokens) / MTOK


class UnknownModelError(LookupError):
    """A call names a model the price list has no price for. It is not made: a call
    that cannot be priced cannot be capped."""


@dataclass(frozen=True)
class PriceList:
    models: Mapping[str, ModelPrice]
    search: Decimal
    """Dollars per web search."""
    as_of: date
    source: str

    def __post_init__(self) -> None:
        if self.search < 0:
            raise ValueError("the search price must be >= 0")

    def _price(self, model: str) -> ModelPrice:
        try:
            return self.models[model]
        except KeyError:
            raise UnknownModelError(f"no price for model {model!r}") from None

    def cost(self, model: str, usage: Usage) -> Decimal:
        """What a call with this usage cost."""
        return self._price(model).tokens(usage) + self.search * usage.searches

    def likely_cost(self, model: str, usage: Usage) -> Decimal:
        """What the provider most likely billed for a call with this usage: never
        more than :meth:`cost`. See :meth:`ModelPrice.likely_tokens`."""
        return self._price(model).likely_tokens(usage) + self.search * usage.searches

    def ceiling(self, model: str, limits: Usage) -> Decimal:
        """The most a call can cost while it stays within ``limits``. Never below
        :meth:`cost` of any usage within them."""
        return self.cost(model, limits)


LIST_PRICES = PriceList(
    models=MappingProxyType(
        {
            "claude-haiku-5-5": ModelPrice(
                input=Decimal("0.10"),
                output=Decimal("0.50"),
                long_prompt=LongPrompt(over=100_000, input=Decimal("0.50"), output=Decimal("2.50")),
            ),
            "claude-sonnet-5-5": ModelPrice(input=Decimal("2"), output=Decimal("10")),
            "claude-opus-5-5": ModelPrice(input=Decimal("4"), output=Decimal("20")),
            # For the week recap (docs/STORY.md); read 2026-12-24.
            "claude-sonnet-5-6": ModelPrice(input=Decimal("2"), output=Decimal("10")),
            "claude-opus-5-6": ModelPrice(input=Decimal("4"), output=Decimal("20")),
        }
    ),
    search=Decimal("0.01"),
    as_of=date(2026, 12, 11),
    source="https://platform.claude.com/docs/en/about-claude/pricing",
)
"""List prices on the Claude API, read on the date given: no batch discount, no prompt
caching. Check the page before a paid run."""


def dollars(amount: Decimal) -> str:
    """``$1.23`` (halves round up); amounts under a cent keep the digits that say what
    they are."""
    if amount != 0 and abs(amount) < CENT:
        return f"${amount.normalize():f}"
    return f"${amount.quantize(CENT, rounding=ROUND_HALF_UP)}"


class BudgetExceededError(Exception):
    """A call's reservation does not fit in what is left under the cap."""


@dataclass(frozen=True)
class Reservation:
    number: int
    amount: Decimal
    label: str


@dataclass(frozen=True)
class Charge:
    label: str
    amount: Decimal
    known: bool
    """False when the call's real cost is not known and its reservation was charged."""


@dataclass
class Ledger:
    """Money one run may spend. Not safe across threads; one event loop uses it."""

    cap: Decimal
    spent: Decimal = ZERO
    charges: list[Charge] = field(default_factory=list)
    _open: dict[int, Reservation] = field(default_factory=dict)
    _next: int = 0

    def __post_init__(self) -> None:
        if not self.cap.is_finite() or self.cap < 0:
            raise ValueError("the cap must be an amount >= 0")

    @property
    def reserved(self) -> Decimal:
        return sum((one.amount for one in self._open.values()), ZERO)

    @property
    def remaining(self) -> Decimal:
        """What a new call may still reserve."""
        return self.cap - self.spent - self.reserved

    def reserve(self, amount: Decimal, label: str) -> Reservation:
        if not amount.is_finite() or amount < 0:
            raise ValueError("a reservation must be an amount >= 0")
        if amount > self.remaining:
            raise BudgetExceededError(
                f"{label} could cost {dollars(amount)}; {dollars(max(self.remaining, ZERO))} "
                f"is left of the {dollars(self.cap)} cap"
            )
        self._next += 1
        reservation = Reservation(self._next, amount, label)
        self._open[reservation.number] = reservation
        return reservation

    def settle(self, reservation: Reservation, actual: Decimal | None) -> Decimal:
        """Replace a reservation by what the call cost (``None``: not known, charge the
        reservation). Returns how far the cost ran over the reservation, 0 normally."""
        if actual is not None and (not actual.is_finite() or actual < 0):
            raise ValueError("a cost must be an amount >= 0")
        if self._open.pop(reservation.number, None) is None:
            raise ValueError(f"reservation {reservation.number} is not open")
        amount = reservation.amount if actual is None else actual
        self.spent += amount
        self.charges.append(Charge(reservation.label, amount, known=actual is not None))
        return max(amount - reservation.amount, ZERO)

    def release(self, reservation: Reservation) -> None:
        """Drop a reservation for a call that was never sent."""
        if self._open.pop(reservation.number, None) is None:
            raise ValueError(f"reservation {reservation.number} is not open")


__all__ = [
    "CENT",
    "LIST_PRICES",
    "ZERO",
    "BudgetExceededError",
    "Charge",
    "Ledger",
    "LongPrompt",
    "ModelPrice",
    "PriceList",
    "Reservation",
    "UnknownModelError",
    "Usage",
    "dollars",
]
