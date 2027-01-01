/** Both lineups side by side (#1427): the rows, and opening and leaving the page. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut, MatchupOut } from "../src/core/api.gen";
import { hasBoth, splitBoth } from "../src/league/both";
import { looksLikeBoth } from "../src/league/both-load";
import { LeagueApp } from "../src/league/LeagueApp";
import { savePlatform, type LeagueFetch } from "../src/league/load";
import { browserTabHistory } from "../src/league/tab-history";
import { against, benchRows, furthest, isLower, playOrder } from "../src/league/Versus";

afterEach(() => {
  cleanup();
  history.replaceState(null, "");
});

const man = (name: string, over: Partial<LineupPlayerOut> = {}): LineupPlayerOut => ({
  playerId: name,
  name,
  position: "QB",
  team: "PHI",
  injury: null,
  projected: 18.4,
  low: 9,
  high: 29,
  counted: null,
  ...over,
});
const MINE = man("Jalen Hurts");
const THEIRS = man("Josh Allen", { projected: 21 });

const BOTH: MatchupOut = {
  week: 16,
  current: true,
  mine: {
    name: "Little Lambs",
    teamId: "1",
    shown: "set",
    projected: 100,
    scored: null,
    bench: [man("Bo Bench", { position: "WR" }), man("Al Bench", { position: "TE" })],
  },
  theirs: { name: "Rams", teamId: "2", shown: "set", projected: 90, scored: null, bench: [] },
  seats: [
    { slot: "QB", mine: MINE, theirs: THEIRS },
    { slot: "FLEX", mine: null, theirs: man("Zed Flex", { position: "WR" }) },
  ],
};

const LINEUP = {
  week: 16,
  team: "Little Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.5,
  oddsBest: 0.5,
  oddsIfTheyFix: null,
  pointsSet: 100,
  pointsBest: 100,
  weeklySource: "sleeper",
  opponentPoints: 90,
  holes: [],
  changes: [],
  upside: null,
  closeCalls: [],
  best: [{ slot: "QB", player: MINE }],
  projectionsAt: "2026-12-27T15:50:00Z",
  rainPending: false,
} as unknown as LineupOut;

/** The League page on the Lineup tab, with the browser's own history. */
async function open(
  over: {
    lineup?: object;
    both?: object;
    /** The answer for each other team asked for. */
    games?: Record<string, object>;
    status?: number;
    at?: string;
    waivers?: object;
  } = {},
) {
  const store = new Map<string, string>();
  const storage = {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
  };
  storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "league-token-0123456789" }));
  savePlatform(storage, "espn");
  storage.setItem("ontheclock.league.espn.v1", "1249989");
  const asked: string[] = [];
  const fetch: LeagueFetch = (url) => {
    asked.push(url);
    const reply = (status: number, body: unknown) =>
      Promise.resolve({ status, json: () => Promise.resolve(body) });
    if (url.endsWith("/api/v1/espn/leagues"))
      return reply(200, [{ leagueId: "1249989", season: 2026, readAt: "2026-12-27T15:00:00Z" }]);
    if (url.includes("/lineup/matchup")) {
      const team = /[?&]team=(\d+)/.exec(url)?.[1] ?? "";
      return reply(over.status ?? 200, { ...BOTH, ...over.both, ...over.games?.[team] });
    }
    if (url.includes("/lineup")) return reply(200, { ...LINEUP, ...over.lineup });
    if (url.includes("/waivers") && over.waivers) return reply(200, over.waivers);
    return reply(404, {});
  };
  const tabHistory = browserTabHistory(window);
  tabHistory.replace(over.at ?? "lineup");
  render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={storage}
      fetch={fetch}
      now={() => Date.now()}
      tabHistory={tabHistory}
    />,
  );
  await screen.findByRole("heading", {
    name: over.at === "week" ? /week 16/i : "Week 16 lineup",
  });
  return asked;
}

const link = () => screen.queryByRole("button", { name: "See both lineups" });
const see = async (): Promise<void> => {
  fireEvent.click(link() as HTMLElement);
  await screen.findByRole("table", { name: "Starters" });
};
const cells = (): string[][] =>
  [...document.querySelectorAll(".otvs-table tbody tr")].map((row) =>
    [...row.children].map((cell) => (cell.textContent ?? "").replace(/\s+/g, " ").trim()),
  );

describe("which row's figure is lower", () => {
  it.each([
    [MINE, THEIRS, true],
    [THEIRS, MINE, false],
    [man("a", { projected: 12.04 }), man("b", { projected: 12 }), false],
    [man("a", { projected: 12 }), man("b", { projected: 12.04 }), false],
    // A doubtful player is shown, and compared, at what he counts for.
    [man("a", { projected: 20, counted: 10 }), man("b", { projected: 12 }), true],
    [man("a", { scored: 3 }), man("b", { scored: 8 }), true],
    // One has points and the other a projection: nothing to compare yet.
    [man("a", { scored: 0 }), man("b"), false],
    [MINE, null, false],
    [null, MINE, false],
  ])("case %#", (player, other, lower) => {
    expect(isLower(player, other)).toBe(lower);
  });
});

it("a page's name in history says whether both lineups are open over it", () => {
  expect(splitBoth("week/both")).toEqual({ tab: "week", both: true });
  expect(splitBoth("lineup")).toEqual({ tab: "lineup", both: false });
  expect(splitBoth("odds/both")).toEqual({ tab: "odds/both", both: false });
});

it("no opponent, a guillotine league or no team left has nothing to open", () => {
  expect(hasBoth(LINEUP)).toBe(true);
  expect(hasBoth({ ...LINEUP, opponent: null })).toBe(false);
  expect(hasBoth({ ...LINEUP, best: [] })).toBe(false);
  expect(hasBoth({ ...LINEUP, survive: { teamsLeft: 5 } } as unknown as LineupOut)).toBe(false);
});

it("only a whole answer counts as one", () => {
  expect(looksLikeBoth(BOTH)).toBe(true);
  for (const body of [null, "x", {}, { ...BOTH, seats: null }, { ...BOTH, theirs: {} }])
    expect(looksLikeBoth(body)).toBe(false);
});

it("benches of different length run on", () => {
  expect(benchRows(BOTH).map((row) => [row.mine?.name, row.theirs])).toEqual([
    ["Bo Bench", null],
    ["Al Bench", null],
  ]);
});

describe("who is above and below what we expected (#1606)", () => {
  const playing = man("Chase Brown", { scored: 24, projected: 28.1, low: 25, before: 14 });
  const final = man("Xavier Worthy", { scored: 6, projected: 6, low: 6, high: 6, before: 10.2 });
  const missed = man("Sam Sat", { scored: 0, projected: 0, low: 0, high: 0, before: 9.4 });
  const close = man("Cal Close", { scored: 11, projected: 11, low: 11, high: 11, before: 10 });

  it("counts his projection as it stands against the one before his game", () => {
    expect(against(playing)).toBe(14.1);
    expect(against(final)).toBe(-4.2);
    expect(against(missed)).toBe(-9.4);
    expect(against(close)).toBeNull(); // within a point
    expect(against(man("Not Yet"))).toBeNull(); // before kickoff, or an older answer
  });

  it("names only those at least 3 off, either one alone, or none", () => {
    const seats = [
      { slot: "RB", mine: final, theirs: playing },
      { slot: "WR", mine: close, theirs: null },
    ];
    expect(furthest(seats)).toMatchObject({
      above: { player: playing, off: 14.1, whose: "theirs" },
      below: { player: final, off: -4.2, whose: "yours" },
    });
    const twoUp = [{ slot: "RB", mine: playing, theirs: close }];
    expect(furthest(twoUp)).toMatchObject({ above: { off: 14.1 }, below: null });
    expect(furthest([{ slot: "RB", mine: close, theirs: null }])).toEqual({
      above: null,
      below: null,
    });
  });

  const seats = [{ slot: "RB", mine: final, theirs: playing }];
  const top = (): string => document.querySelector(".otvs-stood")?.textContent ?? "";

  it("signs each starter's figure and says who stood furthest over the table", async () => {
    await open({ both: { seats } });
    await see();
    expect(top()).toBe(
      "Most above what we expected: C. Brown, +14.1 (theirs). Most below: X. Worthy, −4.2 (yours).",
    );
    const [row] = cells();
    expect(row?.[0]).toContain("6.0against what we expected: −4.2");
    expect(row?.[2]).toContain("24.0against what we expected: +14.1");
    // A best ball league's sides are its best ones: the same figures.
    cleanup();
    await open({ both: { seats, mine: { ...BOTH.mine, shown: "best" } } });
    await see();
    expect(top()).toContain("+14.1");
  });

  it("says nothing over the table of an older read", async () => {
    await open({ both: { seats, current: false } });
    await see();
    expect(top()).toBe("");
    expect(document.querySelectorAll(".otvs-off")).toHaveLength(2);
  });

  it("draws an answer kept from before the figure, with no figures", async () => {
    await open();
    await see();
    expect(document.querySelector(".otvs-off, .otvs-stood")).toBeNull();
  });
});

describe("both lineups on the League page", () => {
  it("shows a row a slot, an empty one as Empty, and gives no advice", async () => {
    const asked = await open();
    await see();
    const [first, flex] = cells();
    expect(first?.[1]).toBe("QB");
    expect(first?.[0]).toContain("J. Hurts");
    expect(first?.[0]).toContain("18.4");
    expect(first?.[2]).toContain("21.0");
    expect(flex).toEqual(["Empty", "FLEX", expect.stringContaining("Z. Flex")]);
    expect(document.querySelector('[data-lower="true"]')?.textContent).toContain("Hurts");
    expect(screen.getByText("Your set lineup")).toBeTruthy();
    expect(screen.queryByText(/isn't your best/)).toBeNull();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Both lineups");
    expect(document.title).toBe("Both lineups · League · Handcuff");
    expect(asked.filter((url) => url.includes("/lineup/matchup"))).toHaveLength(1);
  });

  it("says which figure is a projection and which a score", async () => {
    const [scored, on] = [man("Al Done", { scored: 12, low: 12, high: 12 }), man("Bo On", {})];
    await open({
      both: {
        seats: [
          { slot: "QB", mine: scored, theirs: on },
          { slot: "FLEX", mine: man("Cy Live", { scored: 5, low: 8, high: 20 }), theirs: null },
        ],
      },
    });
    await see();
    const [first, second] = cells();
    expect(first?.[0]).toMatch(/12\.0.*final/);
    expect(first?.[0]).not.toContain("proj");
    expect(first?.[2]).toMatch(/18\.4 proj · /);
    expect(second?.[0]).toMatch(/5\.0.*proj 18\.4/);
  });

  it("says a starter ruled out before he scored didn't play, not that he is final", async () => {
    const none = { scored: 0, projected: 0, low: 0, high: 0 };
    const hurt = man("Cy Hurt", { ...none, injury: "Out" });
    const quiet = man("Di Quiet", none);
    await open({ both: { seats: [{ slot: "WR", mine: hurt, theirs: quiet }] } });
    await see();
    const [row] = cells();
    expect(row?.[0]).toContain("didn't play");
    expect(row?.[0]).not.toContain("final");
    expect(row?.[2]).toContain("final");
  });

  it("a defender we don't rate shows his points and no projection", async () => {
    const defender = man("Defender", { position: null, team: null, projected: 0, low: 0, high: 0 });
    const scored = { ...defender, scored: 6.5, projected: 6.5, low: 6.5, high: 6.5 };
    await open({
      both: {
        seats: [
          { slot: "LB", mine: scored, theirs: defender },
          { slot: "DL", mine: scored, theirs: { ...scored, scored: 3 } },
        ],
      },
    });
    await see();
    expect(cells().slice(0, 2)).toEqual([
      ["Defender6.5", "LB", "Defendernot rated"],
      ["Defender6.5", "DL", "Defender3.0"],
    ]);
    // Only the lower of two scores is dimmed, never a man without one.
    const lower = [...document.querySelectorAll('[data-lower="true"]')];
    expect(lower.map((one) => one.textContent)).toEqual(["Defender3.0"]);
  });

  it("says that a player is on his bye, not that he is projected for nothing", async () => {
    const seats = [
      { slot: "QB", mine: man("Al Bye", { projected: 0 }), theirs: man("Bo On", {}) },
      {
        slot: "FLEX",
        mine: man("Cy Out", { projected: 0, kickoff: "2026-12-27T18:00:00Z" }),
        theirs: null,
      },
    ];
    await open({ both: { seats } });
    await see();
    const [first, second] = cells();
    expect(first?.[0]).toMatch(/0\.0.*bye/);
    expect(first?.[0]).not.toContain("proj");
    // No game listed, but projected: the schedule isn't known.
    expect(first?.[2]).not.toContain("bye");
    expect(second?.[0]).toMatch(/0\.0.*proj/);
  });

  it("says of the chance what the tab's own card says of a pickup", async () => {
    const add = {
      ...{ playerId: "9", name: "Matt Gay", position: "K", team: "WAS", injury: null },
      ...{ perGame: 8, projected: 8, counted: null },
      ...{ updatedAt: null, statusChanged: false, averaged: false },
    };
    const move = {
      ...{ add, drop: null, gain: 8, bid: null, overLimit: null, toIr: null, weeksLeft: null },
      ...{ fromNextWeek: false, addable: "now", after: [], dropStarts: false },
    };
    const waivers = {
      ...{ season: 2026, week: 16, played: [], starters: [], roster: [], moves: [move] },
      ...{ budgetLeft: null, projectionsAt: null, streams: [], linesAt: null, injuriesAt: null },
      ...{ trending: [], trendingAt: null, newsWindow: null, refreshSeconds: null, resting: [] },
      ...{ alerts: [], irReturns: [], weeklySource: "sleeper", lockHold: "", lookAgain: null },
      ...{ smallMoves: false, wednesdayForecast: false, keepsPlayers: false, hasDefenders: false },
      guillotine: null,
    };
    const line = () => document.querySelector(".otl-under[hidden] .otl-odds-line")?.textContent;
    await open({
      lineup: {
        oddsBest: 0.6,
        holes: [{ slot: "K", player: null, reason: "empty", fix: null }],
        changes: [
          { sit: MINE, start: man("Al Start"), moves: [], pointsChange: 2, oddsChange: 0.1 },
        ],
      },
      waivers,
    });
    await waitFor(() =>
      expect(document.querySelector(".otl-odds-line")?.textContent).toContain("before any pickup"),
    );
    await see();
    const page = document.querySelector(".otvs-page .otl-odds-line")?.textContent;
    expect(page).toContain("before any pickup");
    expect(page).toBe(line());
  });

  it("a long slot name is shortened", async () => {
    await open({ both: { seats: [{ slot: "SUPER_FLEX", mine: man("Al On", {}), theirs: null }] } });
    await see();
    expect(cells()[0]?.[1]).toBe("SFLXSUPER FLEX");
    expect(screen.getByText("SFLX").getAttribute("aria-hidden")).toBe("true");
  });

  it("Back returns to the tab as it was left, on the button, and reads nothing", async () => {
    const asked = await open();
    const scroll = vi.fn();
    globalThis.scrollTo = scroll;
    Object.defineProperty(globalThis, "scrollY", { value: 240, configurable: true });
    const before = asked.length;
    await see();
    expect(scroll).toHaveBeenLastCalledWith(0, 0);
    // The tab stays, hidden.
    expect(document.querySelector(".otl-best")?.closest("[hidden]")).not.toBeNull();
    history.back();
    await waitFor(() => expect(link()).not.toBeNull());
    expect(scroll).toHaveBeenLastCalledWith(0, 240);
    expect(document.activeElement).toBe(link());
    expect(document.title).toContain("Lineup");
    expect(asked.slice(before).filter((url) => /lineup$/.test(url))).toEqual([]); // only the other lineup's own read
    Object.defineProperty(globalThis, "scrollY", { value: 0, configurable: true });
  });

  it("the way back on the page and the tab's own button both close it", async () => {
    await open();
    await see();
    fireEvent.click(screen.getByRole("button", { name: /^Back to Lineup/ }));
    expect(link()).not.toBeNull();
    await see();
    fireEvent.click(screen.getByRole("button", { name: "Lineup" }));
    expect(link()).not.toBeNull();
  });

  it("says when the set lineup isn't the best one, with the way to it", async () => {
    await open({ lineup: { holes: [{ slot: "FLEX", player: null, reason: "empty", fix: null }] } });
    await see();
    fireEvent.click(screen.getByRole("button", { name: "See your best lineup" }));
    expect(link()).not.toBeNull();
  });

  it("says when a set lineup isn't known", async () => {
    await open({ both: { theirs: { ...BOTH.theirs, shown: "assumed" } } });
    await see();
    expect(screen.getByText(/Their set lineup isn't known here/)).toBeTruthy();
    expect(screen.getByText("Their best lineup")).toBeTruthy();
  });

  it("an opponent who is gone closes it for good: Back does not come back to it", async () => {
    const entries = history.length;
    await open({ at: "lineup/both", lineup: { opponent: null, oddsSet: null, oddsBest: null } });
    await waitFor(() => expect(browserTabHistory(window).current()).toBe("lineup"));
    expect(history.length).toBe(entries);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Lineup");
  });

  it("without an opponent the card opens nothing", async () => {
    await open({ lineup: { opponent: null, oddsSet: null, oddsBest: null } });
    expect(link()).toBeNull();
  });

  it("a lost read says so and can be tried again", async () => {
    await open({ status: 503 });
    fireEvent.click(link() as HTMLElement);
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Try again/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Back to Lineup/ })).toBeTruthy();
  });
});

describe("who is still to play comes first (#1718)", () => {
  const done = (name: string): LineupPlayerOut => man(name, { scored: 8, low: 8, high: 8 });
  const row = (slot: string, mine: LineupPlayerOut | null, theirs: LineupPlayerOut | null) => ({
    slot,
    mine,
    theirs,
  });
  const heads = (rows: Parameters<typeof playOrder>[0]) =>
    playOrder(rows).map(({ head, rows: of }) => [head, of.map(({ slot }) => slot)]);

  it("once half the rows are done", () => {
    const rows = [
      row("QB", done("a"), done("b")),
      row("RB", done("c"), man("d")),
      row("WR", done("e"), done("f")),
      row("TE", man("g"), done("h")),
    ];
    expect(heads(rows)).toEqual([
      ["Still to play", ["RB", "TE"]],
      ["Done", ["QB", "WR"]],
    ]);
  });

  it("keeps the table's order before that, and when nobody or everybody is done", () => {
    const asItIs = [[null, ["QB", "RB", "WR"]]];
    const early = [
      row("QB", done("a"), done("b")),
      row("RB", man("c"), man("d")),
      row("WR", man("e"), man("f")),
    ];
    expect(heads(early)).toEqual(asItIs);
    expect(heads(early.map(({ slot }) => row(slot, done("a"), done("b"))))).toEqual(asItIs);
  });

  it("does not count one who was ruled out, or an empty spot", () => {
    const out = man("out", { injury: "Out", projected: 0 });
    expect(heads([row("QB", done("a"), out), row("RB", man("c"), null)])).toEqual([
      ["Still to play", ["RB"]],
      ["Done", ["QB"]],
    ]);
  });
});

describe("stepping through every game of the league (#2005)", () => {
  const side = (teamId: string, name: string, points: number, left: number) => ({
    teamId,
    name,
    points,
    left,
    projected: points + 30,
    chance: 0.5,
  });
  const game = (first: ReturnType<typeof side>, second: ReturnType<typeof side>) => ({
    first,
    second,
  });
  const around = {
    games: [
      game(side("1", "Little Lambs", 40, 3), side("2", "Rams", 30, 4)),
      game(side("3", "Third", 55, 2), side("4", "Fourth", 44, 1)),
      game(side("5", "Fifth", 12, 6), side("6", "Sixth", 18, 5)),
    ],
    ranked: [],
    idle: [],
    asOf: "2026-12-27T15:00:00Z",
    before: false,
  };
  const rival = (first: string, second: string) => ({
    mine: { ...BOTH.mine, name: first, teamId: first, shown: "assumed" },
    theirs: { ...BOTH.theirs, name: second, teamId: second },
  });
  const games = { "3": rival("Third", "Fourth"), "5": rival("Fifth", "Sixth") };
  const tab = { teamId: "1", around };

  const press = (name: string): void => {
    fireEvent.click(screen.getByRole("button", { name }));
  };
  const heads = (): string[] =>
    [...(screen.getByRole("table", { name: "Starters" }).querySelectorAll("thead th") ?? [])].map(
      (head) => head.textContent ?? "",
    );
  const shows = async (first: string): Promise<void> => {
    await waitFor(() => expect(heads()[0]).toContain(first));
  };
  const matchups = (asked: readonly string[]): string[] =>
    asked.filter((url) => url.includes("/matchup")).map((url) => url.split("matchup")[1] ?? "");

  it("steps on, back and home, reading each game once", async () => {
    const asked = await open({ lineup: tab, games });
    await see();
    const at = () => document.querySelector(".otvs-at")?.textContent;
    expect(at()).toBe("1 of 3");
    expect(screen.queryByRole("button", { name: "Back to your game" })).toBeNull();
    press("Previous game"); // already at the first
    expect(at()).toBe("1 of 3");
    press("Next game");
    await shows("Third (best)");
    expect(at()).toBe("2 of 3");
    press("Next game");
    await shows("Fifth (best)");
    press("Previous game");
    await shows("Third (best)");
    press("Back to your game");
    await shows("Your set lineup");
    expect(matchups(asked)).toEqual(["", "?team=3", "?team=5"]);
    // One Back leaves the page, however many games were stepped through.
    history.back();
    await waitFor(() => expect(screen.queryByRole("table", { name: "Starters" })).toBeNull());
  });

  it("speaks of you only in your own game, and advises on no other", async () => {
    await open({
      lineup: { ...tab, holes: [{ slot: "WR", player: null, reason: "empty", fix: null }] },
      games,
    });
    await see();
    expect(document.body.textContent).toContain("Your set lineup isn't your best one.");
    press("Next game");
    await shows("Third (best)");
    const root = document.querySelector(".otvs-page")?.cloneNode(true) as HTMLElement;
    root.querySelectorAll("style").forEach((style) => style.remove());
    const page = root.textContent ?? "";
    expect(heads()).toEqual(["Third (best)", "Slot", "Fourth"]);
    expect(page.replace("Back to your game", "")).not.toMatch(/\b(you|your|their lineup)\b/i);
    expect(page).toContain("Third's set lineup isn't known here, so this is their best one.");
    expect(document.querySelector(".otvs-page .otl-seeboth, .otvs-link")).toBeNull();
    const score = screen.getByRole("region", { name: "Third and Fourth" });
    expect(score.textContent).toContain("2 left");
    expect(score.textContent).toContain("55.0");
    expect(score.textContent).toContain("when the league was last read on ESPN");
  });

  it("opens any game from its score, and returns the focus to that score", async () => {
    await open({ lineup: tab, games, at: "week" });
    fireEvent.click(await screen.findByRole("button", { name: "See lineups: Fifth and Sixth" }));
    await shows("Fifth (best)");
    expect(document.querySelector(".otvs-at")?.textContent).toBe("3 of 3");
    history.back();
    await waitFor(() => expect(screen.queryByRole("table", { name: "Starters" })).toBeNull());
    expect(document.activeElement?.getAttribute("data-both-lineups")).toBe("5");
  });

  it("opens another game when my team has none this week", async () => {
    await open({
      lineup: { ...tab, opponent: null, around: { ...around, games: around.games.slice(1) } },
      games,
      at: "week",
    });
    fireEvent.click(await screen.findByRole("button", { name: "See lineups: Third and Fourth" }));
    await shows("Third (best)");
    expect(document.querySelector(".otvs-at")?.textContent).toBe("1 of 2");
    expect(screen.queryByRole("button", { name: "Back to your game" })).toBeNull();
  });
});

describe("a name in both lineups", () => {
  it("opens him, short and full name in one tap", async () => {
    await open();
    await see();
    const taps = [...document.querySelectorAll(".otvs-name .ot-tapname")];
    expect(taps.length).toBeGreaterThan(0);
    const both = taps.filter((tap) => tap.querySelector(".otvs-short") !== null);
    expect(both.every((tap) => tap.querySelector(".otvs-full") !== null)).toBe(true);
    fireEvent.click(taps[0]!);
    expect(await screen.findByRole("dialog")).toBeTruthy();
  });
});
