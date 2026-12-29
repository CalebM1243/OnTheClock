/** Standings with each team's playoff chance, from the answer Playoff odds draws. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LuckOut, PlayoffOdds } from "../src/core/api.gen";
import type { LeagueFetch, Platform } from "../src/league/load";
import { percent } from "../src/league/oddsChart";
import { chancesFrom } from "../src/league/StandingChance";
import { LiveStandingsPanel, StandingsPanel } from "../src/league/Standings";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
/** A window of this kind: a laptop, or a phone. */
const windowOf = (matches: boolean): void => {
  vi.stubGlobal("matchMedia", () => ({
    matches,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
};
beforeEach(() => windowOf(false));

const team = (id: number, wins: number) => ({
  team: id,
  wins,
  losses: 4 - wins,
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
const LUCK: LuckOut = { weeks: [1, 2, 3, 4], teams: [team(1, 4), team(2, 2), team(3, 0)] };
const row = (id: number, playoffs: number[]) => ({ team: id, playoffs, title: playoffs });
const ODDS = {
  weeks: [3, 4],
  teams: [row(1, [0.9, 0.996]), row(2, [0.5, 0.784]), row(3, [0.1, 0.003])],
  swings: [],
  playoffTeams: 2,
  inSeason: true,
  bracket: null,
  mine: 2,
  teamNames: {},
} as unknown as PlayoffOdds;

const answering = (status: number, body: unknown) =>
  vi.fn<LeagueFetch>(() =>
    Promise.resolve({ status, ok: status === 200, json: () => Promise.resolve(body) }),
  );

const oddsAsked = (fetch: ReturnType<typeof answering>): number =>
  fetch.mock.calls.filter(([url]) => url.includes("playoff-odds")).length;

function show(fetch: LeagueFetch, options: { platform?: Platform; luck?: LuckOut } = {}) {
  const { platform = "sleeper", luck = LUCK } = options;
  const open = vi.fn();
  const kept = new Map<string, string>([["ontheclock.token", "k"]]);
  const asking = { fetch, serverUrl: "", token: "k", platform, leagueId: "1", username: undefined };
  const storage = {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
    removeItem: (key: string) => void kept.delete(key),
  };
  render(
    <LiveStandingsPanel
      luck={luck}
      label={(id) => `Team ${id}`}
      mine={2}
      asking={asking}
      page={{ storage, now: () => 0, onOpenTab: open }}
      regularWeeks={14}
    />,
  );
  return open;
}

const chances = (): (string | null)[] =>
  within(screen.getByRole("list"))
    .queryAllByRole("button", { name: / chance$/ })
    .map((button) => button.textContent);

describe("the chances in an odds answer", () => {
  it("are each team's last, after the last week played", () => {
    expect([...(chancesFrom(ODDS)?.of ?? [])]).toEqual([
      [1, 0.996],
      [2, 0.784],
      [3, 0.003],
    ]);
    expect(chancesFrom(ODDS)?.week).toBe(4);
  });

  it("are none once the playoffs or the end of the season have come", () => {
    expect(chancesFrom({ ...ODDS, inSeason: false })).toBeNull();
    expect(chancesFrom({ ...ODDS, bracket: {} as PlayoffOdds["bracket"] })).toBeNull();
    expect(chancesFrom({ ...ODDS, weeks: [] })).toBeNull();
  });
});

describe.each(["sleeper", "espn"] as const)("Standings for a %s league", (platform) => {
  it("shows the figure Playoff odds shows in each row, and on your card", async () => {
    const fetch = answering(200, ODDS);
    const open = show(fetch, { platform });
    await waitFor(() => expect(chances()).toHaveLength(3));
    expect(chances()).toEqual(ODDS.teams.map((t) => `${percent(t.playoffs[1] ?? 0)} playoffs`));
    expect(screen.getByRole("button", { name: "78% playoffs chance" })).toBeTruthy();
    expect(screen.getByRole("button", { name: ">99% playoffs chance" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "78% to make the playoffs" }));
    fireEvent.click(screen.getByRole("button", { name: "<1% playoffs chance" }));
    expect(open.mock.calls).toEqual([["odds"], ["odds"]]);
    expect(oddsAsked(fetch)).toBe(1);
  });
});

it("shows nothing, and no error, where there are no odds", async () => {
  const fetch = answering(500, {});
  show(fetch);
  await waitFor(() => expect(document.querySelector(".otl-stand-chance")).toBeNull());
  expect(oddsAsked(fetch)).toBe(1);
  expect(document.querySelector(".otl-stand-mychance")).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByRole("list").textContent).toContain("against");
});

it.each([
  ["before week 1", { ...LUCK, weeks: [] }],
  ["after the last regular week", { ...LUCK, weeks: [14] }],
])("asks for no chances %s", (_, luck) => {
  const fetch = answering(200, ODDS);
  show(fetch, { luck });
  expect(document.querySelector(".otl-stand-chance")).toBeNull();
  if (luck.weeks.length === 0) expect(oddsAsked(fetch)).toBe(0);
});

it("still shows them in the last regular week", async () => {
  show(answering(200, ODDS), { luck: { ...LUCK, weeks: [13] } });
  await waitFor(() => expect(chances()).toHaveLength(3));
});

it("says which week the chances are from where this week's scores are in the table", () => {
  windowOf(true);
  const side = (id: number) => ({ teamId: String(id), points: 90 + id, left: 1 });
  const lineup = {
    week: 5,
    around: {
      asOf: null,
      before: false,
      idle: [3],
      ranked: [],
      games: [{ first: side(1), second: side(2) }],
    },
  } as unknown as LineupOut;
  render(
    <StandingsPanel
      luck={LUCK}
      label={(id) => `Team ${id}`}
      mine={2}
      chances={chancesFrom(ODDS)}
      week={{ lineup, regularWeeks: 14, now: 0 }}
    />,
  );
  expect(screen.getByRole("button", { name: "If scores hold" })).toBeTruthy();
  expect(document.querySelector(".otl-stand-odds-head")?.textContent).toBe(
    "Playoffs, after week 4",
  );
  expect(document.querySelector(".otl-stand-mychance")?.textContent).toBe(
    "78% to make the playoffs, after week 4",
  );
  expect(document.body.textContent).toContain("forecast from after week 4");
});

it("heads a laptop's column", () => {
  windowOf(true);
  render(<StandingsPanel luck={LUCK} label={(id) => `Team ${id}`} chances={chancesFrom(ODDS)} />);
  expect(document.querySelector(".otl-stand-odds-head")?.textContent).toBe("Playoffs");
  const rows = [...document.querySelectorAll(".otl-stand-odds")].map((c) => c.textContent);
  expect(rows[0]).toContain(">99%");
  expect(rows[1]).toContain("78% chance of the playoffs");
  expect(document.querySelector(".otl-stand-pts")?.textContent).toContain("against");
});
