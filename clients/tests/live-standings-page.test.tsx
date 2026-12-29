/** Standings with this week's scores: what is asked for, and when nothing is. */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LuckOut } from "../src/core/api.gen";
import { keepAnswer } from "../src/league/last-answer";
import { answerId } from "../src/league/kept";
import type { LeagueFetch } from "../src/league/load";
import { pullAll } from "../src/league/pull-bus";
import { LiveStandingsPanel } from "../src/league/Standings";

const NOW = Date.parse("2026-10-11T20:00:00Z");
const team = (id: number, wins: number, losses: number) => ({
  team: id,
  wins,
  losses,
  ties: 0,
  allPlayWins: 0,
  allPlayLosses: 0,
  allPlayTies: 0,
  expectedWins: wins,
  luck: 0,
  pointsFor: 100 * id,
  pointsAgainst: 100,
  byWeek: [],
});
const LUCK: LuckOut = { weeks: [4], teams: [team(1, 1, 0), team(2, 0, 1)] };
const side = (id: number, points: number) => ({
  teamId: String(id),
  name: `Team ${id}`,
  points,
  left: 1,
  chance: null,
  projected: null,
});
const LINEUP = {
  week: 5,
  team: "Team 2",
  opponent: null,
  opponentPoints: null,
  pointsSet: 0,
  holes: [],
  changes: [],
  closeCalls: [],
  best: [],
  notes: [],
  upside: null,
  around: {
    asOf: null,
    before: false,
    idle: [],
    ranked: [],
    games: [{ first: side(2, 99), second: side(1, 1) }],
  },
};

function memory() {
  const kept = new Map<string, string>([["ontheclock.token", "k"]]);
  return {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
    removeItem: (key: string) => void kept.delete(key),
  };
}

const answered = () =>
  vi.fn<LeagueFetch>(() =>
    Promise.resolve({
      status: 200,
      ok: true,
      json: () => Promise.resolve(LINEUP),
    }),
  );

function show(fetch: LeagueFetch, storage = memory(), luck = LUCK) {
  // The playoff chances are read too (standings-chances.test.tsx): not counted here.
  const lineupOnly: LeagueFetch = (url, init) =>
    url.includes("playoff-odds")
      ? Promise.resolve({ status: 404, ok: false, json: () => Promise.resolve({}) })
      : fetch(url, init);
  const asking = {
    fetch: lineupOnly,
    serverUrl: "",
    token: "k",
    platform: "espn" as const,
    leagueId: "1",
    username: undefined,
  };
  render(
    <LiveStandingsPanel
      luck={luck}
      label={(id) => `Team ${id}`}
      asking={asking}
      page={{ storage, now: () => NOW }}
      regularWeeks={undefined}
    />,
  );
}

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true, now: NOW }));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const held = () => screen.findByRole("group", { name: "Which standings to show" });
const storedUnder = () =>
  answerId(
    { storage: memory(), token: "k", platform: "espn", leagueId: "1", username: null },
    "lineup",
  )!;

describe("Standings and the lineup answer", () => {
  it("asks for the lineup when none is kept, and a pull is left to the page", async () => {
    const fetch = answered();
    show(fetch);
    await held();
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(await pullAll()).toBe(false);
  });

  it("asks nothing while the kept answer is as new as the page's pace", async () => {
    const fetch = answered();
    const storage = memory();
    keepAnswer(storage, storedUnder(), LINEUP, NOW - 60_000);
    show(fetch, storage);
    await held();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("asks again when the kept answer is older than that", async () => {
    const fetch = answered();
    const storage = memory();
    keepAnswer(storage, storedUnder(), LINEUP, NOW - 10 * 60_000);
    show(fetch, storage);
    await held();
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
  });

  it("asks nothing where no week could be added", () => {
    const fetch = answered();
    show(fetch, memory(), { ...LUCK, standingsDiffer: true });
    expect(fetch).not.toHaveBeenCalled();
  });
});
