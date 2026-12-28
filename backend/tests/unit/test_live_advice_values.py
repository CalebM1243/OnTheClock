"""The live advice's numbers as the clients get them: the taste for risk and upside in
an option's value, and how finely a finding's numbers are sent."""

from __future__ import annotations

import pytest

from ontheclock.recommend.live import advise_draft
from ontheclock.recommend.team import TeamSettings
from tests.unit.test_recommend_live import (
    BASELINES,
    context_for,
    drafted,
    finding,
    option,
)


def test_a_players_swing_counts_against_him_and_his_upside_for_him() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    findings = [finding("q2", "scheme_team", spread_pct=0.1, upside_pct=0.2)]
    even = TeamSettings(risk_aversion=0.0, upside_appetite=0.0)
    bold = TeamSettings(risk_aversion=0.5, upside_appetite=1.0)

    plain, taken = (
        option(advise_draft(engine, "m1", BASELINES, findings, team=team), "q2")
        for team in (even, bold)
    )

    # A swing of a tenth of his points at a half, and a fifth of them as upside.
    assert taken.value == pytest.approx(plain.value + taken.points * (0.2 - 0.05))


def test_a_findings_numbers_are_sent_rounded() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    findings = [
        finding("q2", "scheme_team", points_pct=0.0123456),
        finding("q2", "injury_risk", games_expected=11.26),
    ]

    shown = {
        one.criterion: one
        for one in option(advise_draft(engine, "m1", BASELINES, findings), "q2").findings
    }

    assert shown["injury_risk"].games == 11.3
    change = shown["scheme_team"].points_change
    assert change == round(change, 4)
    assert change != round(change, 3)
