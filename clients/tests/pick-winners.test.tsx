import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LuckTeamOut, PlayoffOdds } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import type { LeagueFetch } from "../src/league/load";
import {
  allWeeksKnown,
  CHECKED_GAMES,
  finalTable,
  keyOf,
  likelier,
  loadPicks,
  movedPlaces,
  type Pairing,
  pairings,
  type Picks,
  savePicks,
  verdict,
  whateverHappens,
} from "../src/league/pick-winners";
import { canPick, MEDIAN_WHY, OWN_ORDER, PickWinners, sentence } from "../src/league/PickWinners";

afterEach(cleanup);

const team = (
  id: number,
  wins: number,
  losses: number,
  pointsFor = 100,
  ties = 0,
): LuckTeamOut => ({
  team: id,
  wins,
  losses,
  ties,
  pointsFor,
  pointsAgainst: 100,
  allPlayWins: 0,
  allPlayLosses: 0,
  allPlayTies: 0,
  expectedWins: 0,
  luck: 0,
  byWeek: [],
});

const game = (week: number, a: number, b: number, chance = 0.6): Pairing => ({
  week,
  a,
  b,
  chance,
});

/** Both teams' rows of a pairing, as the server lists them. */
const rows = (week: number, a: number, b: number, chance = 0.6) => [
  { week, team: a, opponent: b, chance },
  { week, team: b, opponent: a, chance: 1 - chance },
];

const ODDS: PlayoffOdds = {
  weeks: [11, 12],
  playoffTeams: 2,
  regularWeeks: 4,
  inSeason: true,
  mine: 3,
  teamNames: { "1": "Ants", "2": "Bees", "3": "Cats", "4": "Dogs" },
  readAt: "2027-11-30T03:00:00Z",
  teams: [1, 2, 3, 4].map((id) => ({ team: id, playoffs: [0.5], title: [0.2], places: [] })),
  swings: [],
  bracket: null,
  ahead: [...rows(13, 1, 2), ...rows(13, 3, 4, 0.3), ...rows(14, 1, 3), ...rows(14, 2, 4)],
  medianGame: false,
};
const NOW = [team(1, 2, 0, 250), team(2, 1, 1, 240), team(3, 1, 1, 200), team(4, 0, 2, 150)];

describe("pick the winners: the table", () => {
  it("lists each pairing once, week by week", () => {
    expect(pairings(ODDS).map(keyOf)).toEqual(["13:1:2", "13:3:4", "14:1:3", "14:2:4"]);
    expect(likelier(pairings(ODDS)[1] as Pairing)).toBe(4);
  });

  it("adds the chosen results and orders by wins, a tie as half, then points", () => {
    const after = finalTable(NOW, pairings(ODDS), { "13:1:2": 2, "13:3:4": 3 });
    expect(after.map((t) => [t.team, t.wins, t.losses])).toEqual([
      [1, 2, 1],
      [2, 2, 1],
      [3, 2, 1],
      [4, 0, 3],
    ]);
    const tied = finalTable([team(1, 1, 1, 90), team(2, 0, 0, 500, 2), team(3, 0, 2)], [], {});
    expect(tied.map((t) => t.team)).toEqual([2, 1, 3]);
    expect(movedPlaces(NOW, after).get(3)).toBe(0);
    expect(movedPlaces(NOW, finalTable(NOW, pairings(ODDS), { "13:1:2": 2 })).get(2)).toBe(0);
  });

  it("works with an odd number of teams, where one sits out", () => {
    const after = finalTable([team(1, 0, 1), team(2, 1, 0), team(3, 1, 0)], [game(2, 1, 2)], {
      "2:1:2": 1,
    });
    expect(after.map((t) => t.team)).toEqual([3, 1, 2]);
  });

  it.each([4, 6, 8])("says in, out or level around %i playoff places", (places) => {
    const table = Array.from({ length: 10 }, (_, i) => team(i + 1, 10 - i, i));
    expect(verdict(table, places, places)).toEqual({ kind: "in" });
    expect(verdict(table, places + 1, places)).toEqual({ kind: "out" });
    const level = [...table.slice(0, places - 1), team(90, 1, 9), team(91, 1, 9, 500)];
    expect(verdict(level, 90, places)).toEqual({ kind: "level", others: 1 });
    expect(verdict(table, 99, places)).toBeNull();
  });

  it("never says in while points could change it, or with too many games open", () => {
    const even = [team(1, 1, 0, 900), team(2, 1, 0, 100)];
    const found = whateverHappens(even, [], {}, 1);
    expect([...(found?.in ?? [])]).toEqual([]);
    expect([...(found?.out ?? [])]).toEqual([]);
    const many = Array.from({ length: CHECKED_GAMES + 1 }, (_, i) => game(i + 3, 1, 2));
    expect(whateverHappens(even, many, {}, 1)).toBeNull();
    expect(whateverHappens(even, many, { "3:1:2": 1 }, 1)).not.toBeNull();
  });

  it("knows when a week has no games listed", () => {
    expect(allWeeksKnown(ODDS)).toBe(true); // weeks 13 and 14 are what is left
    expect(allWeeksKnown({ ...ODDS, regularWeeks: 5 })).toBe(false);
    expect(allWeeksKnown({ ...ODDS, weeks: [] })).toBe(false);
  });
});

/** A small repeatable generator. */
function random(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 48271) % 2147483647;
    return state / 2147483647;
  };
}

/** Every way the open games can end, each judged with no help from points. */
function byTrying(
  teams: readonly LuckTeamOut[],
  games: readonly Pairing[],
  places: number,
): { in: number[]; out: number[] } {
  const always = new Set(teams.map((t) => t.team));
  const never = new Set(teams.map((t) => t.team));
  for (let n = 0; n < 3 ** games.length; n++) {
    const after = new Map(teams.map((t) => [t.team, { ...t }]));
    let rest = n;
    for (const g of games) {
      const a = after.get(g.a) as { wins: number; losses: number; ties: number };
      const b = after.get(g.b) as { wins: number; losses: number; ties: number };
      const way = rest % 3;
      rest = Math.floor(rest / 3);
      if (way === 0) {
        a.wins += 1;
        b.losses += 1;
      } else if (way === 1) {
        b.wins += 1;
        a.losses += 1;
      } else {
        a.ties += 1;
        b.ties += 1;
      }
    }
    for (const t of teams) {
      const found = verdict([...after.values()], t.team, places);
      if (found?.kind !== "in") always.delete(t.team);
      if (found?.kind !== "out") never.delete(t.team);
    }
  }
  const sorted = (set: Set<number>): number[] => [...set].sort((a, b) => a - b);
  return { in: sorted(always), out: sorted(never) };
}

describe("pick the winners: whatever happens", () => {
  it("agrees with trying every result on 200 made-up tables", () => {
    const next = random(7);
    let certain = 0;
    for (let round = 0; round < 200; round++) {
      const count = 4 + Math.floor(next() * 7);
      const teams = Array.from({ length: count }, (_, i) =>
        team(i + 1, Math.floor(next() * 9), Math.floor(next() * 5), next() * 900, +(next() > 0.9)),
      );
      const games = Array.from({ length: Math.floor(next() * 7) }, (_, i) => {
        const a = 1 + Math.floor(next() * count);
        const b = 1 + ((a + Math.floor(next() * (count - 1))) % count);
        return game(20 + i, a, b);
      });
      const places = 1 + Math.floor(next() * (count - 1));
      const found = whateverHappens(teams, games, {}, places);
      const tried = byTrying(teams, games, places);
      expect([...(found?.in ?? [])].sort((a, b) => a - b)).toEqual(tried.in);
      expect([...(found?.out ?? [])].sort((a, b) => a - b)).toEqual(tried.out);
      certain += tried.in.length + tried.out.length;
    }
    expect(certain).toBeGreaterThan(100);
  });
});

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

describe("pick the winners: what is kept", () => {
  it("keeps the choices per league and season and drops a week once it is final", () => {
    const store = new Store();
    const picks: Picks = { "13:1:2": 2, "14:1:3": 1 };
    savePicks(store, "sleeper:1", 2027, picks);
    savePicks(store, "espn:2", 2027, { "13:3:4": 3 });
    expect(loadPicks(store, "sleeper:1", 2027, pairings(ODDS))).toEqual(picks);
    expect(loadPicks(store, "sleeper:1", 2028, pairings(ODDS))).toEqual({});
    const later = pairings({ ...ODDS, weeks: [11, 12, 13] });
    expect(loadPicks(store, "sleeper:1", 2027, later)).toEqual({ "14:1:3": 1 });
    savePicks(store, "sleeper:1", 2027, {});
    expect(loadPicks(store, "sleeper:1", 2027, pairings(ODDS))).toEqual({});
    expect(loadPicks(store, "espn:2", 2027, pairings(ODDS))).toEqual({ "13:3:4": 3 });
    store.data.set("ontheclock.league.picks.v1", "not json");
    expect(loadPicks(store, "espn:2", 2027, pairings(ODDS))).toEqual({});
  });
});

const card = (teams: readonly LuckTeamOut[], weeks = [11, 12]) => ({
  moves: [],
  teams: [],
  weeksGraded: 2,
  season: 2027,
  teamNames: {},
  luck: { weeks, teams },
});

function show(odds: PlayoffOdds, body: unknown = card(NOW), store = new Store()) {
  const fetch = vi.fn<LeagueFetch>(() =>
    Promise.resolve({ status: 200, json: () => Promise.resolve(body) }),
  );
  const source = {
    serverUrl: "https://s.example",
    fetch,
    token: "t".repeat(20),
    platform: "sleeper" as const,
    leagueId: "1",
    username: "someone",
  };
  const view = render(<PickWinners odds={odds} team={odds.mine} source={source} storage={store} />);
  return { fetch, store, view };
}

const lines = (): string[] =>
  within(screen.getByRole("list", { name: "The table with these results" }))
    .getAllByRole("listitem")
    .map((li) => li.textContent ?? "");

const press = (name: string): void => {
  fireEvent.click(screen.getByRole("button", { name }));
};

describe("pick the winners: the card", () => {
  it("chooses, fills in and clears without another request", async () => {
    const { fetch, store } = show(ODDS);
    await screen.findByRole("heading", { name: "Pick the winners" });
    expect(screen.getByRole("status").textContent).toContain("Level on wins with 1 team.");
    press("Cats (you)");
    expect(screen.getByRole("button", { name: "Cats (you)" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
    expect(store.data.get("ontheclock.league.picks.v1")).toContain('"13:3:4":3');
    press("Week 14");
    press("Cats (you)");
    press("Bees");
    expect(screen.getByRole("status").textContent).toMatch(/results\.|decide it\./);
    press("Fill in the likelier winners");
    expect(lines()[0]).toContain("Ants");
    press("Clear");
    expect(screen.getByRole("button", { name: "Clear" }).hasAttribute("disabled")).toBe(true);
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("takes a choice back with a second tap and shows places moved", async () => {
    show(ODDS);
    await screen.findByRole("heading", { name: "Pick the winners" });
    press("Cats (you)");
    expect(lines().join(" ")).toContain("up 1");
    press("Cats (you)");
    expect(lines().join(" ")).not.toContain("up 1");
  });

  it("marks who is in or out whatever happens once every week is listed", async () => {
    const odds = { ...ODDS, weeks: [12, 13], regularWeeks: 3, ahead: rows(14, 1, 2) };
    show(odds, card([team(1, 9, 0), team(2, 5, 4), team(3, 1, 8), team(4, 0, 9)], [12, 13]));
    await screen.findByRole("heading", { name: "Pick the winners" });
    expect(lines()[0]).toContain("In whatever happens");
    expect(lines()[3]).toContain("Out whatever happens");
  });

  it("drops the whatever-happens words once every game is chosen", async () => {
    const odds = { ...ODDS, weeks: [12, 13], regularWeeks: 3, ahead: rows(14, 1, 2) };
    show(odds, card([team(1, 9, 0), team(2, 5, 4), team(3, 1, 8), team(4, 0, 9)], [12, 13]));
    await screen.findByRole("heading", { name: "Pick the winners" });
    press("Ants");
    expect(lines().join(" ")).not.toContain("whatever");
  });

  it("says why nothing is certain where the league also plays the median", async () => {
    show({ ...ODDS, medianGame: true });
    await screen.findByText(MEDIAN_WHY);
    expect(lines().join(" ")).not.toContain("whatever");
  });

  it("leaves out in and out where the league orders its own way", async () => {
    show({ ...ODDS, ownOrder: true });
    await screen.findByRole("heading", { name: "Pick the winners" });
    expect(screen.getByRole("status").textContent).toBe(OWN_ORDER);
    expect(document.querySelector("[data-cut]")).toBeNull();
  });

  it.each([
    ["the playoffs", { inSeason: false }],
    ["a best ball league", { bestBall: true }],
    ["before week 1", { weeks: [] }],
    ["no games left", { ahead: [] }],
  ])("is not there in %s", (_, change) => {
    const odds = { ...ODDS, ...change };
    expect(canPick(odds)).toBe(false);
    const { fetch, view } = show(odds);
    expect(view.container.textContent).toBe("");
    expect(fetch).not.toHaveBeenCalled();
  });

  it("is not there when the records are of other weeks than the odds", async () => {
    const { fetch, view } = show(ODDS, card(NOW, [11]));
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    await Promise.resolve();
    expect(view.container.textContent).toBe("");
  });

  it("words the sentence for another team, and asks for one", () => {
    const table = finalTable(NOW, [], {});
    expect(sentence(ODDS, table, 1)).toBe("Ants: In with these results.");
    expect(sentence(ODDS, table, 4)).toBe("Dogs: Out with these results.");
    expect(sentence(ODDS, table, null)).toContain("Pick your team");
  });
});
