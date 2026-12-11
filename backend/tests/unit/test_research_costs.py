from __future__ import annotations

import contextlib
import random
from datetime import date
from decimal import Decimal

import pytest

from ontheclock.research.costs import (
    LIST_PRICES,
    BudgetExceededError,
    Ledger,
    LongPrompt,
    ModelPrice,
    PriceList,
    UnknownModelError,
    Usage,
    dollars,
)

D = Decimal


def test_usage_adds_and_compares_with_limits() -> None:
    total = Usage(10, 2, 1) + Usage(5, 3, 0)
    assert total == Usage(15, 5, 1)
    assert Usage(10, 2, 1).within(Usage(10, 2, 1))
    assert not Usage(11, 2, 1).within(Usage(10, 2, 1))
    assert not Usage(10, 3, 1).within(Usage(10, 2, 1))
    assert not Usage(10, 2, 2).within(Usage(10, 2, 1))


@pytest.mark.parametrize("bad", [-1, 1.5, True, "3"])
def test_usage_takes_whole_numbers_only(bad: object) -> None:
    with pytest.raises(ValueError, match="whole number"):
        Usage(input_tokens=bad)  # type: ignore[arg-type]


def test_cost_is_tokens_at_their_rates_plus_searches() -> None:
    prices = PriceList(
        models={"m": ModelPrice(input=D("2"), output=D("10"))},
        search=D("0.01"),
        as_of=date(2027, 1, 1),
        source="test",
    )
    # 10,000 in at $2 a million, 1,500 out at $10 a million, 3 searches at a cent.
    assert prices.cost("m", Usage(10_000, 1_500, 3)) == D("0.02") + D("0.015") + D("0.03")
    assert prices.cost("m", Usage()) == 0


def test_a_long_prompt_pays_the_long_rates_on_everything() -> None:
    price = ModelPrice(
        input=D("0.10"),
        output=D("0.50"),
        long_prompt=LongPrompt(over=100_000, input=D("0.50"), output=D("2.50")),
    )
    assert price.tokens(Usage(100_000, 1_000)) == D("0.0100") + D("0.0005")
    assert price.tokens(Usage(100_001, 1_000)) == D("0.0500005") + D("0.0025")


def test_prices_that_would_break_the_ceiling_are_refused() -> None:
    with pytest.raises(ValueError, match="below the standard"):
        ModelPrice(
            input=D("1"),
            output=D("5"),
            long_prompt=LongPrompt(over=10, input=D("0.5"), output=D("5")),
        )
    with pytest.raises(ValueError, match="below the standard"):
        ModelPrice(
            input=D("1"),
            output=D("5"),
            long_prompt=LongPrompt(over=10, input=D("1"), output=D("4")),
        )
    with pytest.raises(ValueError, match=">= 0"):
        ModelPrice(input=D("-1"), output=D("5"))
    with pytest.raises(ValueError, match="threshold"):
        LongPrompt(over=-1, input=D("1"), output=D("1"))
    with pytest.raises(ValueError, match="search price"):
        PriceList(models={}, search=D("-0.01"), as_of=date(2027, 1, 1), source="test")


def test_a_model_without_a_price_cannot_be_costed() -> None:
    with pytest.raises(UnknownModelError, match="claude-nobody"):
        LIST_PRICES.cost("claude-nobody", Usage(1, 1))
    with pytest.raises(UnknownModelError):
        LIST_PRICES.ceiling("claude-nobody", Usage(1, 1))


def test_no_usage_within_the_limits_costs_more_than_the_ceiling() -> None:
    rng = random.Random(7)  # noqa: S311 (test data, not secrets)
    for model in LIST_PRICES.models:
        for _ in range(400):
            limits = Usage(rng.randrange(1, 400_000), rng.randrange(1, 20_000), rng.randrange(0, 9))
            used = Usage(
                rng.randrange(0, limits.input_tokens + 1),
                rng.randrange(0, limits.output_tokens + 1),
                rng.randrange(0, limits.searches + 1),
            )
            assert LIST_PRICES.cost(model, used) <= LIST_PRICES.ceiling(model, limits)


def test_the_list_prices_are_the_ones_read_from_the_pricing_page() -> None:
    million = Usage(1_000_000, 0)
    out = Usage(0, 1_000_000)
    assert LIST_PRICES.cost("claude-sonnet-5-5", million) == 2
    assert LIST_PRICES.cost("claude-sonnet-5-5", out) == 10
    assert LIST_PRICES.cost("claude-opus-5-5", million) == 4
    assert LIST_PRICES.cost("claude-opus-5-5", out) == 20
    assert LIST_PRICES.cost("claude-haiku-5-5", Usage(100_000, 0)) == D("0.01")
    assert LIST_PRICES.cost("claude-haiku-5-5", out) == D("0.5")
    assert LIST_PRICES.cost("claude-haiku-5-5", million) == D("0.5")  # a long prompt
    assert LIST_PRICES.cost("claude-haiku-5-5", Usage(0, 0, 1000)) == 10
    assert LIST_PRICES.as_of == date(2026, 12, 11)


def test_dollars_reads_like_money() -> None:
    assert dollars(D("12.3456")) == "$12.35"
    assert dollars(D("0")) == "$0.00"
    assert dollars(D("0.0035")) == "$0.0035"
    assert dollars(D("0.01")) == "$0.01"
    assert (dollars(D("43.345")), dollars(D("21.525")), dollars(D("-0.125"))) == (
        "$43.35",
        "$21.53",
        "$-0.13",
    )


def test_a_reservation_holds_money_until_it_is_settled() -> None:
    ledger = Ledger(D("1.00"))
    first = ledger.reserve(D("0.60"), "a")
    assert ledger.reserved == D("0.60")
    assert ledger.remaining == D("0.40")
    with pytest.raises(
        BudgetExceededError, match=r"b could cost \$0.50; \$0.40 is left of the \$1.00"
    ):
        ledger.reserve(D("0.50"), "b")
    assert ledger.settle(first, D("0.25")) == 0
    assert (ledger.spent, ledger.reserved, ledger.remaining) == (D("0.25"), D(0), D("0.75"))
    second = ledger.reserve(D("0.75"), "b")  # exactly what is left fits
    assert ledger.remaining == 0
    assert ledger.settle(second, D("0.75")) == 0
    assert ledger.spent == D("1.00")
    with pytest.raises(BudgetExceededError):
        ledger.reserve(D("0.01"), "c")
    assert ledger.reserve(D("0"), "free").amount == 0


def test_an_unknown_cost_is_charged_the_whole_reservation() -> None:
    ledger = Ledger(D("1.00"))
    reservation = ledger.reserve(D("0.30"), "a")
    assert ledger.settle(reservation, None) == 0
    assert ledger.spent == D("0.30")
    assert [(c.label, c.amount, c.known) for c in ledger.charges] == [("a", D("0.30"), False)]


def test_a_cost_over_its_reservation_is_charged_and_reported() -> None:
    ledger = Ledger(D("1.00"))
    reservation = ledger.reserve(D("0.30"), "a")
    assert ledger.settle(reservation, D("0.45")) == D("0.15")
    assert ledger.spent == D("0.45")
    assert ledger.charges[0].known


def test_a_released_reservation_costs_nothing() -> None:
    ledger = Ledger(D("1.00"))
    reservation = ledger.reserve(D("0.90"), "a")
    ledger.release(reservation)
    assert (ledger.spent, ledger.remaining) == (D(0), D("1.00"))
    assert ledger.charges == []
    with pytest.raises(ValueError, match="not open"):
        ledger.release(reservation)
    with pytest.raises(ValueError, match="not open"):
        ledger.settle(reservation, D("0.1"))


def test_the_ledger_refuses_amounts_that_are_not_amounts() -> None:
    with pytest.raises(ValueError, match="cap"):
        Ledger(D("-1"))
    with pytest.raises(ValueError, match="cap"):
        Ledger(D("NaN"))
    with pytest.raises(ValueError, match="cap"):
        Ledger(D("Infinity"))
    ledger = Ledger(D("1"))
    for bad in (D("-0.01"), D("NaN"), D("Infinity")):
        with pytest.raises(ValueError, match="reservation"):
            ledger.reserve(bad, "a")
    reservation = ledger.reserve(D("0.5"), "a")
    for bad in (D("-0.01"), D("NaN")):
        with pytest.raises(ValueError, match="cost"):
            ledger.settle(reservation, bad)
    assert ledger.reserved == D("0.5")  # still open after the refused settles


def test_spending_never_passes_the_cap_while_costs_stay_within_reservations() -> None:
    rng = random.Random(3)  # noqa: S311 (test data, not secrets)
    for _ in range(200):
        ledger = Ledger(D(rng.randrange(0, 500)) / 100)
        open_ = []
        for step in range(60):
            amount = D(rng.randrange(0, 120)) / 100
            with contextlib.suppress(BudgetExceededError):
                open_.append(ledger.reserve(amount, str(step)))
            if open_ and rng.random() < 0.6:
                reservation = open_.pop(rng.randrange(len(open_)))
                if rng.random() < 0.2:
                    ledger.settle(reservation, None)
                else:
                    ledger.settle(reservation, reservation.amount * D(rng.randrange(0, 101)) / 100)
            assert ledger.spent + ledger.reserved <= ledger.cap
        assert ledger.spent == sum(charge.amount for charge in ledger.charges)
