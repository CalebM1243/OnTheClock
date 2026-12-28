"""A league's rules in plain words (issue #2038). Pure: the callers read the league.

Nothing is guessed. A setting the platform didn't send is left out, and a scoring rule
with no words here is listed under "Other" by the name the platform gives it."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from ontheclock.adapters.espn.mapping import SCORING, UNREAD_PREFIX
from ontheclock.espn_stat_names import NAMES

MAX_DIFFERENT = 4


@dataclass(frozen=True)
class Row:
    label: str
    value: str


@dataclass(frozen=True)
class Group:
    title: str
    rows: tuple[Row, ...]
    closed: bool = False


@dataclass(frozen=True)
class Facts:
    """What a platform told about a league. ``None``: it didn't say."""

    slots: Sequence[str] = ()
    """Each lineup spot once per count, in the engine's names; bench ``BN``, injured
    reserve ``IR``."""
    taxi: int | None = None
    scoring: Mapping[str, float] = field(default_factory=dict)
    """Points per unit by Sleeper's stat keys, as the advice counts them."""
    points_allowed: Sequence[tuple[str, float]] | None = None
    """``(band, points)`` where the platform's bands aren't Sleeper's (ESPN)."""
    pickups: Sequence[Row] = ()
    trades: Sequence[Row] = ()
    season: Sequence[Row] = ()
    median: bool = False
    best_ball: bool = False
    position_limits: Mapping[str, int] = field(default_factory=dict)
    """The most players of a position a team may have (ESPN)."""


# ---------------------------------------------------------------------------- words


def number(value: float) -> str:
    """``4``, ``0.5``, ``-2``: no trailing zeros."""
    return f"{round(value, 2):g}"


def points(value: float) -> str:
    return f"{number(value)} {'point' if abs(value) == 1 else 'points'}"


def counted(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else many or one + 's'}"


def per_yard(rate: float, unit: str) -> str:
    """``0.04`` a yard reads "1 point for each 25 yards"; ``0.03``, "3 points for each
    100 yards"."""
    each = 1 / abs(rate)
    sign = -1 if rate < 0 else 1
    head, past, start = unit.partition(" past ")  # "yards past 30", not "yard past 30s"
    many = f"{head}s{past}{start}"
    if abs(each - round(each)) < 0.01 and round(each) >= 1:
        n = round(each)
        return (
            f"{points(sign)} for each {unit}" if n == 1 else (f"{points(sign)} for each {n} {many}")
        )
    return f"{points(rate * 100)} for each 100 {many}"


SPOTS = (
    ("QB", "Quarterback"),
    ("RB", "Running back"),
    ("WR", "Wide receiver"),
    ("TE", "Tight end"),
    ("FLEX", "Flex (RB, WR or TE)"),
    ("WRRB_FLEX", "Flex (RB or WR)"),
    ("REC_FLEX", "Flex (WR or TE)"),
    ("SUPER_FLEX", "Super flex (QB, RB, WR or TE)"),
    ("K", "Kicker"),
    ("DEF", "Team defense"),
    ("DL", "Defensive lineman"),
    ("LB", "Linebacker"),
    ("DB", "Defensive back"),
    ("IDP_FLEX", "Any defender"),
    ("BN", "Bench"),
    ("IR", "Injured reserve"),
)
PLURALS = {
    "QB": ("quarterback", "quarterbacks"),
    "RB": ("running back", "running backs"),
    "WR": ("wide receiver", "wide receivers"),
    "TE": ("tight end", "tight ends"),
    "K": ("kicker", "kickers"),
    "DEF": ("team defense", "team defenses"),
    "LB": ("linebacker", "linebackers"),
}
"""The positions an ESPN limit can name, one and many."""
DEFENDERS = frozenset({"DL", "LB", "DB", "IDP_FLEX"})

_YARDS = {
    "pass_yd": ("Passing", "Passing yards", "passing yard"),
    "rush_yd": ("Rushing", "Rushing yards", "rushing yard"),
    "rec_yd": ("Catching", "Receiving yards", "receiving yard"),
    "kr_yd": ("Special teams", "Kick return yards", "return yard"),
    "pr_yd": ("Special teams", "Punt return yards", "return yard"),
    "def_kr_yd": ("Defense", "Kick return yards", "return yard"),
    "def_pr_yd": ("Defense", "Punt return yards", "return yard"),
    "fg_ret_yd": ("Defense", "Missed field goal return yards", "return yard"),
    "blk_kick_ret_yd": ("Defense", "Blocked kick return yards", "return yard"),
    "idp_int_ret_yd": ("Defenders", "Interception return yards", "return yard"),
    "idp_fum_ret_yd": ("Defenders", "Fumble return yards", "return yard"),
    "idp_sack_yd": ("Defenders", "Sack yards", "sack yard"),
    "int_ret_yd": ("Defense", "Interception return yards", "return yard"),
    "fum_ret_yd": ("Defense", "Fumble return yards", "return yard"),
    "sack_yd": ("Defense", "Sack yards", "sack yard"),
    "fgm_yds": ("Kicking", "Field goal yards", "field goal yard"),
    "fgm_yds_over_30": ("Kicking", "Field goal yards past 30", "yard past 30"),
}

# group -> key -> label, in the order shown. Each value is points for one.
_EACH: dict[str, dict[str, str]] = {
    "Passing": {
        "pass_td": "Passing touchdown",
        "pass_int": "Interception thrown",
        "pass_2pt": "Two-point pass",
        "pass_cmp": "Completion",
        "pass_inc": "Incompletion",
        "pass_att": "Pass attempt",
        "pass_fd": "Passing first down",
        "pass_sack": "Sacked",
        "pass_int_td": "Interception returned for a touchdown",
    },
    "Rushing": {
        "rush_td": "Rushing touchdown",
        "rush_2pt": "Two-point run",
        "rush_att": "Carry",
        "rush_fd": "Rushing first down",
    },
    "Catching": {
        "rec": "Catch",
        "bonus_rec_te": "Tight end catch, extra",
        "bonus_rec_rb": "Running back catch, extra",
        "bonus_rec_wr": "Wide receiver catch, extra",
        "rec_td": "Receiving touchdown",
        "rec_2pt": "Two-point catch",
        "rec_fd": "Receiving first down",
        "rec_tgt": "Target",
        "rec_0_4": "Catch of 0 to 4 yards",
        "rec_5_9": "Catch of 5 to 9 yards",
        "rec_10_19": "Catch of 10 to 19 yards",
        "rec_20_29": "Catch of 20 to 29 yards",
        "rec_30_39": "Catch of 30 to 39 yards",
    },
    "Fumbles": {
        "fum": "Fumble",
        "fum_lost": "Fumble lost",
        "fum_rec_td": "Fumble recovered for a touchdown",
    },
    "Kicking": {
        "xpm": "Extra point",
        "xpa": "Extra point tried",
        "xpmiss": "Missed extra point",
        "fgm": "Field goal",
        "fga": "Field goal tried",
        "fgm_0_19": "Field goal, 0 to 19 yards",
        "fgm_20_29": "Field goal, 20 to 29 yards",
        "fgm_30_39": "Field goal, 30 to 39 yards",
        "fgm_40_49": "Field goal, 40 to 49 yards",
        "fgm_50p": "Field goal, 50 yards or more",
        "fgm_50_59": "Field goal, 50 to 59 yards",
        "fgm_60p": "Field goal, 60 yards or more",
        "fgmiss": "Missed field goal",
        "fgmiss_0_19": "Missed field goal, 0 to 19 yards",
        "fgmiss_20_29": "Missed field goal, 20 to 29 yards",
        "fgmiss_30_39": "Missed field goal, 30 to 39 yards",
        "fgmiss_40_49": "Missed field goal, 40 to 49 yards",
        "fgmiss_50p": "Missed field goal, 50 yards or more",
        "fgmiss_50_59": "Missed field goal, 50 to 59 yards",
        "fgmiss_60p": "Missed field goal, 60 yards or more",
    },
    "Defense": {
        "sack": "Sack",
        "int": "Interception",
        "fum_rec": "Fumble recovery",
        "ff": "Forced fumble",
        "def_td": "Defensive touchdown",
        "def_st_td": "Return touchdown",
        "safe": "Safety",
        "blk_kick": "Blocked kick",
        "def_2pt": "Two-point try returned",
        "def_pass_def": "Pass broken up",
        "def_st_ff": "Forced fumble on a return",
        "def_st_fum_rec": "Fumble recovery on a return",
        "tkl_loss": "Tackle for loss",
        "qb_hit": "Quarterback hit",
        "def_3_and_out": "Three and out",
        "def_4_and_stop": "Fourth down stop",
        "pts_allow": "Point allowed",
        "yds_allow": "Yard allowed",
        "def_kr_td": "Kick return touchdown",
        "def_pr_td": "Punt return touchdown",
        "tkl_solo": "Solo tackle",
        "tkl_ast": "Assisted tackle",
        "def_st_tkl_solo": "Tackle on a return",
        "def_forced_punts": "Forced punt",
    },
    "Bonuses": {
        "bonus_pass_yd_300": "300 to 399 passing yards",
        "bonus_pass_yd_400": "400 passing yards or more",
        "bonus_pass_cmp_25": "25 completions or more",
        "bonus_rush_yd_100": "100 to 199 rushing yards",
        "bonus_rush_yd_200": "200 rushing yards or more",
        "bonus_rush_att_20": "20 carries or more",
        "bonus_rec_yd_100": "100 to 199 receiving yards",
        "bonus_rec_yd_200": "200 receiving yards or more",
        "bonus_rush_rec_yd_100": "100 to 199 rushing and receiving yards",
        "bonus_rush_rec_yd_200": "200 rushing and receiving yards or more",
        "bonus_fd_qb": "Quarterback first down, extra",
        "bonus_fd_rb": "Running back first down, extra",
        "bonus_fd_wr": "Wide receiver first down, extra",
        "bonus_fd_te": "Tight end first down, extra",
        "pass_td_40p": "Passing touchdown of 40 yards or more, extra",
        "pass_td_50p": "Passing touchdown of 50 yards or more, extra",
        "pass_cmp_40p": "Completion of 40 yards or more, extra",
        "rush_td_40p": "Rushing touchdown of 40 yards or more, extra",
        "rush_td_50p": "Rushing touchdown of 50 yards or more, extra",
        "rush_40p": "Run of 40 yards or more, extra",
        "rec_td_40p": "Receiving touchdown of 40 yards or more, extra",
        "rec_td_50p": "Receiving touchdown of 50 yards or more, extra",
        "rec_40p": "Catch of 40 yards or more, extra",
        "bonus_def_int_td_50p": "Interception return touchdown of 50 yards or more, extra",
        "bonus_def_fum_td_50p": "Fumble return touchdown of 50 yards or more, extra",
    },
    "Special teams": {
        "st_td": "Return touchdown by a player",
        "st_ff": "Forced fumble on a return",
        "st_fum_rec": "Fumble recovery on a return",
        "st_tkl_solo": "Tackle on a return",
        "kr_td": "Kick return touchdown",
        "pr_td": "Punt return touchdown",
    },
    "Defenders": {
        "idp_tkl": "Tackle",
        "idp_tkl_solo": "Solo tackle",
        "idp_tkl_ast": "Assisted tackle",
        "idp_tkl_loss": "Tackle for loss",
        "idp_sack": "Sack",
        "idp_int": "Interception",
        "idp_ff": "Forced fumble",
        "idp_fum_rec": "Fumble recovery",
        "idp_def_td": "Touchdown",
        "idp_safe": "Safety",
        "idp_pass_def": "Pass broken up",
        "idp_blk_kick": "Blocked kick",
        "idp_qb_hit": "Quarterback hit",
        "idp_pass_def_3p": "3 passes broken up or more, extra",
        "bonus_sack_2p": "2 sacks or more in a game, extra",
        "bonus_tkl_10p": "10 tackles or more in a game, extra",
    },
}
GROUP_ORDER = (
    "Passing",
    "Rushing",
    "Catching",
    "Fumbles",
    "Kicking",
    "Defense",
    "Bonuses",
    "Special teams",
    "Defenders",
    "Other",
)

POINT_BANDS = (
    ("pts_allow_0", "0"),
    ("pts_allow_1_6", "1 to 6"),
    ("pts_allow_7_13", "7 to 13"),
    ("pts_allow_14_20", "14 to 20"),
    ("pts_allow_21_27", "21 to 27"),
    ("pts_allow_28_34", "28 to 34"),
    ("pts_allow_35p", "35 or more"),
)
YARD_BANDS = (
    ("yds_allow_0_100", "under 100"),
    ("yds_allow_100_199", "100 to 199"),
    ("yds_allow_200_299", "200 to 299"),
    ("yds_allow_300_349", "300 to 349"),
    ("yds_allow_350_399", "350 to 399"),
    ("yds_allow_400_449", "400 to 449"),
    ("yds_allow_450_499", "450 to 499"),
    ("yds_allow_500_549", "500 to 549"),
    ("yds_allow_550p", "550 or more"),
)
_BAND_KEYS = frozenset(key for key, _ in (*POINT_BANDS, *YARD_BANDS))


def _steps(bands: Sequence[tuple[str, float]]) -> str | None:
    """ "0: 10, 1 to 6: 7"; ``None`` when none of them pays."""
    if not any(value for _, value in bands):
        return None
    return ", ".join(f"{band}: {number(value)}" for band, value in bands)


def _band_rows(facts: Facts) -> list[Row]:
    table = facts.scoring
    allowed = facts.points_allowed
    if allowed is None:
        allowed = [(band, table[key]) for key, band in POINT_BANDS if key in table]
    yards = [(band, table[key]) for key, band in YARD_BANDS if key in table]
    found = (("By points allowed", _steps(allowed)), ("By yards allowed", _steps(yards)))
    return [Row(label, value) for label, value in found if value is not None]


_SHARED = frozenset({93, 94, 101, 102, 103, 104, 105, 122, 124, 125, 205, 206})
"""ESPN rules that share one key: one of them left unread differs from the first, not by
position."""
_BAND_STATS = {121: "18 to 21", 125: "46 or more"}
"""The points-allowed rules the mapping may leave unread although the band row says them."""


def _unread_name(stat: int) -> str:
    name = NAMES.get(stat)
    if name is None:
        return f"A rule we can't name (ESPN's number {stat})"
    # A rule the mapping reads is only left over when a position is paid differently.
    return f"{name}, for some positions" if stat in SCORING and stat not in _SHARED else name


def _other(key: str, value: float) -> Row:
    if key.startswith(UNREAD_PREFIX):
        return Row(_unread_name(int(key.removeprefix(UNREAD_PREFIX))), points(value))
    return Row(key, points(value))


def _said_by_band(key: str, value: float, facts: Facts) -> bool:
    """Whether "By points allowed" already says this very rule."""
    if not key.startswith(UNREAD_PREFIX):
        return False
    band = _BAND_STATS.get(int(key.removeprefix(UNREAD_PREFIX)))
    return (band, value) in (facts.points_allowed or ())


def scoring_groups(facts: Facts) -> list[Group]:
    """The scoring rules that pay something, grouped as a manager looks for them."""
    paid = {key: value for key, value in facts.scoring.items() if value and key not in _BAND_KEYS}
    rows: dict[str, list[Row]] = {title: [] for title in GROUP_ORDER}
    for key, (title, label, unit) in _YARDS.items():
        if key in paid:
            rows[title].append(Row(label, per_yard(paid.pop(key), unit)))
    for title, labels in _EACH.items():
        rows[title].extend(
            Row(label, points(paid.pop(key))) for key, label in labels.items() if key in paid
        )
    rows["Defense"].extend(_band_rows(facts))
    rows["Other"].extend(
        _other(key, value)
        for key, value in sorted(paid.items())
        if not _said_by_band(key, value, facts)
    )
    return [
        Group(title, tuple(rows[title]), closed=title == "Defenders")
        for title in GROUP_ORDER
        if rows[title]
    ]


def lineup_group(facts: Facts) -> Group | None:
    rows = [Row(label, str(n)) for key, label in SPOTS if (n := facts.slots.count(key))]
    if facts.taxi:
        rows.append(Row("Taxi squad", str(facts.taxi)))
    if limits := [
        f"{cap} {words[cap != 1]}"
        for key, words in PLURALS.items()
        if (cap := facts.position_limits.get(key))
    ]:
        rows.append(Row("Most on one team", ", ".join(limits)))
    return Group("Lineup", tuple(rows)) if rows else None


def _catches(rec: float) -> str | None:
    if rec in (0.5, 1.0):
        return None
    return "Catches score nothing." if rec == 0 else f"A catch is worth {points(rec)}."


def different(facts: Facts) -> list[str]:
    """What sets this league apart from most, the biggest first, at most four."""
    table = facts.scoring
    slots = facts.slots
    found: list[str | None] = []
    if table:
        found.append(_catches(table.get("rec", 0.0)))
        if extra := table.get("bonus_rec_te", 0.0):
            found.append(f"Tight ends get {points(extra)} extra for a catch.")
    if "SUPER_FLEX" in slots or slots.count("QB") > 1:
        found.append("Two quarterbacks can start.")
    if table:
        if (td := table.get("pass_td", 0.0)) != 4:
            found.append(f"A passing touchdown is worth {points(td)}.")
        if (yard := table.get("pass_yd", 0.0)) and abs(yard - 0.04) > 0.0005:
            found.append(f"Passing yards: {per_yard(yard, 'yard')}.")
    if DEFENDERS.intersection(slots):
        found.append("Single defenders start, not only team defenses.")
    if facts.median:
        found.append("Each week you also play the league's middle score.")
    if slots and "K" not in slots:
        found.append("There is no kicker.")
    return [line for line in found if line is not None][:MAX_DIFFERENT]


def rules(facts: Facts) -> list[Group]:
    """Every group that has something to say, in the page's order."""
    lineup = lineup_group(facts)
    groups = [] if lineup is None else [lineup]
    groups += scoring_groups(facts)
    for title, rows in (
        ("Pickups", facts.pickups),
        ("Trades", facts.trades),
        ("Season", facts.season),
    ):
        if rows:
            groups.append(Group(title, tuple(rows)))
    return groups
