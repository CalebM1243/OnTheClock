import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { WaiverAdvice, WaiverAlert, WaiverPlayer } from "../src/core/api.gen";
import { AdviceView } from "../src/league/LeagueApp";
import { actionText, limitText } from "../src/league/news-alerts";

afterEach(cleanup);

const QB: WaiverPlayer = {
  playerId: "1",
  name: "Al Passer",
  position: "QB",
  team: "KC",
  injury: null,
  perGame: 20,
  updatedAt: null,
  statusChanged: false,
  averaged: false,
  counted: null,
  projected: 21,
};
const NOTE = "Your league allows 2 at QB. Check that this fits.";

const ADVICE: WaiverAdvice = {
  played: [],
  week: 4,
  season: 2026,
  budgetLeft: null,
  projectionsAt: null,
  starters: [],
  roster: [],
  moves: [
    {
      add: QB,
      drop: null,
      gain: 12,
      bid: null,
      overLimit: 2,
      toIr: null,
      weeksLeft: null,
      fromNextWeek: false,
      after: [],
      dropStarts: false,
      addable: null,
    },
  ],
  streams: [],
  linesAt: null,
  injuriesAt: null,
  trendingAt: "2026-10-01T00:00:00Z",
  newsWindow: null,
  refreshSeconds: null,
  resting: [],
  trending: [
    {
      player: QB,
      adds: 5,
      gain: 12,
      drop: null,
      worthClaim: true,
      addable: null,
      overLimit: 2,
      toIr: null,
    },
  ],
  alerts: [],
  hasDefenders: false,
  weeklySource: "sleeper",
  smallMoves: false,
  wednesdayForecast: false,
  lockHold: "",
  keepsPlayers: false,
  irReturns: [],
  lookAgain: null,
  guillotine: null,
};

describe("position limits and defensive players", () => {
  it("notes a suggestion over the limit, and only that", () => {
    expect(limitText(2, QB)).toBe(NOTE);
    expect(limitText(null, QB)).toBe("");
    expect(limitText(undefined, QB)).toBe("");
  });

  it("notes it on moves and trending players", () => {
    render(<AdviceView advice={ADVICE} now={0} onRefresh={() => {}} />);
    expect(screen.getAllByText(NOTE)).toHaveLength(2);
  });

  it("notes it in the news alerts", () => {
    const alert: WaiverAlert = {
      kind: "rising",
      inSetLineup: null,
      started: false,
      inactivesOut: false,
      player: QB,
      inLineup: false,
      pointsAtStake: 12,
      weeks: 3,
      action: "claim",
      replacement: null,
      adds: null,
      overLimit: 2,
    };
    expect(actionText(alert)).toContain(NOTE);
    const fix: WaiverAlert = { ...alert, action: "replace", replacement: ADVICE.moves[0]! };
    expect(actionText(fix)).toContain(NOTE);
  });

  it("says defensive players are never dropped, only where there are some", () => {
    const line = /never suggest dropping them/;
    render(<AdviceView advice={ADVICE} now={0} onRefresh={() => {}} />);
    expect(screen.queryByText(line)).toBeNull();
    cleanup();
    render(<AdviceView advice={{ ...ADVICE, hasDefenders: true }} now={0} onRefresh={() => {}} />);
    expect(screen.getByText(line)).toBeTruthy();
  });

  it("doesn't say ESPN's defenders have no projections (#1654)", () => {
    const go = { platform: "espn", leagueId: "1" } as const;
    const advice = { ...ADVICE, hasDefenders: true };
    render(<AdviceView advice={advice} now={0} onRefresh={() => {}} go={go} />);
    expect(screen.getByText("We never suggest dropping a defensive player.")).toBeTruthy();
    expect(screen.queryByText(/don't have projections for defensive/)).toBeNull();
  });
});

describe("locked roster spots", () => {
  it.each([
    ["ir", /injured reserve has to come out/],
    ["drops", /you would drop have games that have started/],
  ] as const)("says why there is no move (%s)", (lockHold, why) => {
    render(<AdviceView advice={{ ...ADVICE, moves: [], lockHold }} now={0} onRefresh={() => {}} />);
    expect(screen.getByText(why).textContent).toContain("Look again on Tuesday.");
    expect(screen.queryByText(/No add beats your roster/)).toBeNull();
  });

  it.each(["ir", "drops"] as const)("names Sleeper in a Sleeper league (%s)", (lockHold) => {
    const go = { platform: "sleeper", leagueId: "1" } as const;
    const advice = { ...ADVICE, moves: [], lockHold };
    render(<AdviceView advice={advice} now={0} onRefresh={() => {}} go={go} />);
    const note = screen.getByText(/Look again on Tuesday/).textContent;
    expect(note).toContain("Sleeper");
    expect(note).not.toContain("ESPN");
  });

  it("says no add is worth it when the locks aren't the reason", () => {
    render(<AdviceView advice={{ ...ADVICE, moves: [] }} now={0} onRefresh={() => {}} />);
    screen.getByText(/No add beats your roster/);
    expect(screen.queryByText(/Look again on Tuesday/)).toBeNull();
  });

  it("points at the defense when it is the only pickup", () => {
    const stream = {
      add: QB,
      addPoints: 9,
      current: null,
      currentPoints: 0,
      drop: null,
      needsDrop: false,
      bid: null,
      addable: null,
    };
    const advice = { ...ADVICE, moves: [], linesAt: "2026-10-14T16:00:00Z", streams: [stream] };
    render(<AdviceView advice={advice} now={0} onRefresh={() => {}} />);
    screen.getByText("No other pickup is worth a claim. The defense below is worth a look.");
    expect(screen.queryByText(/No add beats your roster/)).toBeNull();
    cleanup();
    render(<AdviceView advice={{ ...advice, lockHold: "ir" }} now={0} onRefresh={() => {}} />);
    expect(screen.queryByText(/No other pickup/)).toBeNull();
  });
});
