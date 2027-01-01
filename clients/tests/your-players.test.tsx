/** "Your players" (issue #2036): how the leagues' answers join by player, and the page. */
import { undraftedAll } from "../src/league/AllLeagues";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut, MatchupOut, WaiverAdvice } from "../src/core/api.gen";
import {
  BUSY_MS,
  KEEP_MS,
  NO_TEAM,
  type LeagueWeek,
  type MyLeague,
} from "../src/league/all-leagues";
import {
  bothWays,
  cheerFor,
  fromLineup,
  fromMatchup,
  heldText,
  isOut,
  joinPlayers,
  spanText,
  type Held,
  type LeagueRoster,
} from "../src/league/all-players";
import { parseDeepLink } from "../src/league/deep-link";
import { PLAYERS_ID } from "../src/league/league-count";
import { BEFORE_WEEK_ONE } from "../src/league/load";
import { TABS } from "../src/league/tabs";
import { forgetBoth, YourPlayers, type YourPlayersProps } from "../src/league/YourPlayers";

afterEach(() => {
  cleanup();
  forgetBoth();
  vi.useRealTimers();
});

const league = (leagueId: string, name: string, platform: "sleeper" | "espn" = "sleeper") =>
  ({
    platform,
    leagueId,
    name,
    teams: 12,
    username: platform === "sleeper" ? "me" : null,
    undrafted: false,
    draftAt: null,
    over: false,
    readAt: null,
  }) satisfies MyLeague;

const OFFICE = league("1", "Office");
const FAMILY = league("2", "Family", "espn");
const SCHOOL = league("3", "School");

const held = (playerId: string, name: string, more: Partial<Held> = {}): Held => ({
  playerId,
  name,
  position: "WR",
  team: "CIN",
  injury: null,
  scored: null,
  expected: 10,
  seat: null,
  current: true,
  ...more,
});

const roster = (of: MyLeague, more: Partial<LeagueRoster> = {}): LeagueRoster => ({
  league: of,
  starts: [],
  bench: [],
  against: [],
  ...more,
});

const names = (rows: readonly { player: Held }[]) => rows.map((row) => row.player.name);

describe("the address", () => {
  it("opens this list, under a name no tab has", () => {
    expect(parseDeepLink("#your-players")?.tab).toBe(PLAYERS_ID);
    // A tab of the same id would open this list in its place (the All players list).
    expect(TABS.map((tab) => tab.id)).not.toContain(PLAYERS_ID);
  });
});

describe("joining players", () => {
  it("counts one man over three leagues on two sites", () => {
    const rows = joinPlayers([
      roster(OFFICE, { starts: [held("s1", "D.J. Moore", { expected: 12.4 })] }),
      roster(FAMILY, { starts: [held("e1", "DJ Moore", { expected: 15.1 })] }),
      roster(SCHOOL, { bench: [held("s1", "D.J. Moore", { expected: 14 })] }),
    ]);
    expect(rows).toHaveLength(1);
    expect(heldText(rows[0]!)).toBe("Starts in 2, bench in 1");
    expect(rows[0]!.scored).toBeNull();
    expect(spanText(rows[0]!.expected!)).toBe("12.4 to 15.1");
  });

  it("joins a suffix and a club written two ways", () => {
    const rows = joinPlayers([
      roster(OFFICE, { starts: [held("s1", "Brian Robinson Jr.", { team: "WAS" })] }),
      roster(FAMILY, { starts: [held("e1", "Brian Robinson", { team: "WSH" })] }),
    ]);
    expect(rows).toHaveLength(1);
  });

  it("keeps apart two of one name, club and position, on every site", () => {
    const rows = joinPlayers([
      roster(OFFICE, { starts: [held("s1", "Mike Williams"), held("s2", "Mike Williams")] }),
      roster(FAMILY, { starts: [held("e1", "Mike Williams")] }),
      roster(SCHOOL, { starts: [held("s1", "Mike Williams")] }),
    ]);
    expect(rows.map((row) => row.starts.length)).toEqual([2, 1, 1]);
  });

  it("needs the position and the club as well as the name", () => {
    const rows = joinPlayers([
      roster(OFFICE, { starts: [held("s1", "Josh Allen", { position: "QB", team: "BUF" })] }),
      roster(FAMILY, { starts: [held("e1", "Josh Allen", { position: "DL", team: "JAX" })] }),
    ]);
    expect(rows).toHaveLength(2);
  });

  it("joins a defense by its club, whatever the site calls it", () => {
    const def = { position: "DEF", team: "KC" };
    const rows = joinPlayers([
      roster(OFFICE, { starts: [held("KC", "Kansas City Chiefs", def)] }),
      roster(FAMILY, { starts: [held("-16012", "Chiefs D/ST", def)] }),
    ]);
    expect(rows).toHaveLength(1);
  });

  it("a traded player joins only once both sites show his new club", () => {
    const at = (team: string) => ({ team });
    const before = joinPlayers([
      roster(OFFICE, { starts: [held("s1", "Davante Adams", at("NYJ"))] }),
      roster(FAMILY, { starts: [held("e1", "Davante Adams", at("LV"))] }),
    ]);
    expect(before).toHaveLength(2);
  });

  it("says who to cheer for and who goes both ways", () => {
    const rows = joinPlayers([
      roster(OFFICE, {
        starts: [held("1", "Ours"), held("2", "Both")],
        against: [held("9", "Them")],
      }),
      roster(SCHOOL, { starts: [held("1", "Ours")], against: [held("2", "Both")] }),
    ]);
    expect(names(cheerFor(rows))).toEqual(["Ours"]);
    expect(names(bothWays(rows))).toEqual(["Both"]);
    // A man who only plays against you is not one of your players.
    expect(names(rows)).toEqual(["Ours", "Both"]);
  });

  it("cheers for nobody who has nothing and has nothing to come", () => {
    const out = held("1", "Hurt", { seat: { state: "done" } as never, expected: null });
    const rows = joinPlayers([
      roster(OFFICE, { starts: [out, held("2", "Plays")], against: [] }),
      roster(SCHOOL, { starts: [held("2", "Plays")], against: [out] }),
    ]);
    expect(names(cheerFor(rows))).toEqual(["Plays"]);
    expect(names(bothWays(rows))).toEqual([]);
  });

  it("puts a defender nobody has a number for after those with one", () => {
    const rows = joinPlayers([
      roster(OFFICE, {
        starts: [held("1", "Tackler", { expected: null }), held("2", "Catcher", { expected: 0.4 })],
      }),
    ]);
    expect(names(rows)).toEqual(["Catcher", "Tackler"]);
  });

  it("orders by leagues, then points, and leaves a number out where none is known", () => {
    const rows = joinPlayers([
      roster(OFFICE, {
        starts: [held("1", "Low", { expected: 3 }), held("2", "High", { expected: 20 })],
        bench: [held("3", "Unknown", { expected: null })],
      }),
    ]);
    expect(names(rows)).toEqual(["High", "Low", "Unknown"]);
    expect(rows[2]!.expected).toBeNull();
    expect(heldText(rows[2]!)).toBe("Bench in 1");
  });
});

const man = (name: string, more: Partial<LineupPlayerOut> = {}): LineupPlayerOut => ({
  playerId: name,
  name,
  position: "RB",
  team: "KC",
  injury: null,
  projected: 10,
  low: 3,
  high: 18,
  counted: null,
  ...more,
});

const lineup = (more: Partial<LineupOut> = {}) =>
  ({
    week: 16,
    team: "Us",
    opponent: "Them",
    startersKnown: true,
    setSeats: [{ slot: "RB", player: man("Starter") }],
    best: [{ slot: "RB", player: man("Best") }],
    ...more,
  }) as unknown as LineupOut;

const week = (mine: Partial<LineupOut> = {}, theirs: unknown = null): LeagueWeek =>
  ({ kind: "ok", missing: null, work: { mine: lineup(mine), theirs } }) as unknown as LeagueWeek;

const both = (mine: string, theirs: string): MatchupOut =>
  ({
    week: 16,
    current: true,
    seats: [{ slot: "RB", mine: man(mine), theirs: man(theirs) }],
    mine: { bench: [man("Sitter", { scored: 4.5, finished: true })] },
    theirs: { bench: [man("Their sitter")] },
  }) as unknown as MatchupOut;

describe("one league's players", () => {
  it("takes the other team's starters, not their bench", () => {
    const got = fromMatchup(OFFICE, both("Mine", "Theirs"));
    expect(got.against.map((p) => p.name)).toEqual(["Theirs"]);
    expect(got.bench.map((p) => p.scored)).toEqual([4.5]);
  });

  it("without an opponent: your lineup, and the bench from the waiver answer", () => {
    const theirs = {
      roster: [
        { playerId: "Starter", name: "Starter" },
        { playerId: "Spare", name: "Spare", shown: { counted: null, projected: 7 } },
      ],
    } as unknown as WaiverAdvice;
    const ok = week({ opponent: null }, theirs) as Extract<LeagueWeek, { kind: "ok" }>;
    const got = fromLineup(SCHOOL, ok.work)!;
    expect(got.starts.map((p) => p.name)).toEqual(["Starter"]);
    expect(got.bench.map((p) => [p.name, p.scored, p.expected])).toEqual([["Spare", null, 7]]);
    expect(got.noBench).toBe(false);
  });

  it("best ball and unset lineups count the best one", () => {
    const ok = week({ startersKnown: false }) as Extract<LeagueWeek, { kind: "ok" }>;
    expect(fromLineup(SCHOOL, ok.work)!.starts.map((p) => p.name)).toEqual(["Best"]);
  });

  it("a knocked-out team is out", () => {
    const ok = week({ knockedOut: { week: 9 } }) as Extract<LeagueWeek, { kind: "ok" }>;
    expect(isOut(ok.work)).toBe(true);
  });
});

/** A man whose game is on, over or still to come. */
const on = (name: string, scored: number, more: Partial<LineupPlayerOut> = {}) =>
  man(name, { locked: true, scored, low: scored, high: scored + 12, ...more });
const over = (name: string, scored: number, more: Partial<LineupPlayerOut> = {}) =>
  man(name, { locked: true, scored, projected: scored, low: scored, high: scored, ...more });
const ahead = (name: string, projected: number, more: Partial<LineupPlayerOut> = {}) =>
  man(name, {
    projected,
    kickoff: "2026-12-20T18:00:00Z",
    meets: { opponent: "DAL", home: true },
    ...more,
  });

const lineups = (
  starts: readonly LineupPlayerOut[],
  bench: readonly LineupPlayerOut[] = [],
  against: readonly LineupPlayerOut[] = [],
  current = true,
): MatchupOut =>
  ({
    week: 16,
    current,
    seats: Array.from({ length: Math.max(starts.length, against.length) }, (_, i) => ({
      slot: "RB",
      mine: starts[i] ?? null,
      theirs: against[i] ?? null,
    })),
    mine: { bench },
    theirs: { bench: [] },
  }) as unknown as MatchupOut;

describe("the order", () => {
  it("starters first, then who is on, still to play and done, then points", () => {
    const rows = joinPlayers([
      fromMatchup(
        OFFICE,
        lineups(
          [over("Done", 30), ahead("Later", 12), on("Now low", 2), on("Now high", 9)],
          [over("Bench done", 40), ahead("Bench later", 5), man("Bye", { projected: 0 })],
        ),
      ),
    ]);
    expect(names(rows)).toEqual([
      ...["Now high", "Now low", "Later", "Done"],
      ...["Bench later", "Bench done", "Bye"],
    ]);
    expect(rows.map((row) => row.state)).toEqual([
      "on",
      "on",
      "ahead",
      "done",
      "ahead",
      "done",
      "done",
    ]);
  });

  it("starting anywhere comes before the bench everywhere, and more leagues first inside", () => {
    const rows = joinPlayers([
      fromMatchup(OFFICE, lineups([ahead("One", 20)], [ahead("Benched", 30), ahead("Split", 5)])),
      fromMatchup(SCHOOL, lineups([ahead("Split", 5)], [ahead("Benched", 30)])),
    ]);
    expect(names(rows)).toEqual(["Split", "One", "Benched"]);
  });
});

describe("scored or expected", () => {
  it("keeps both, and never mixes one league's projection with another's score", () => {
    const [row] = joinPlayers([
      fromMatchup(OFFICE, lineups([on("Him", 4, { projected: 15 })])),
      fromMatchup(SCHOOL, lineups([on("Him", 6, { projected: 17 })])),
      // This league was last read before his game.
      fromMatchup(league("4", "Old"), lineups([ahead("Him", 99)], [], [], false)),
    ]);
    expect(row!.scored).toEqual({ low: 4, high: 6 });
    expect(row!.expected).toEqual({ low: 15, high: 17 });
    expect(row!.state).toBe("on");
  });

  it("counts a doubtful player as Lineup does, and expects nothing on a bye", () => {
    const got = fromMatchup(
      OFFICE,
      lineups([man("Doubtful", { projected: 12, counted: 7 }), man("Bye", { projected: 0 })]),
    );
    expect(got.starts.map((p) => p.expected)).toEqual([7, null]);
  });

  it("a game over by the club's score is done, whatever the range says", () => {
    const game = { points: 20, against: 10, opponent: "DAL", state: "over", time: null } as const;
    const him = on("Him", 8, { game: { ...game, asOf: "2026-12-20T18:00:00Z" } });
    expect(joinPlayers([fromMatchup(OFFICE, lineups([him]))])[0]!.state).toBe("done");
  });

  it("without an opponent, the bench is the lineup answer's, with its scores", () => {
    const mine = { opponent: null, bench: [over("Sat", 11)], reserve: [man("Hurt")] };
    const ok = week(mine) as Extract<LeagueWeek, { kind: "ok" }>;
    const got = fromLineup(SCHOOL, ok.work)!;
    expect(got.starts.map((p) => p.name)).toEqual(["Starter"]);
    expect(got.bench.map((p) => [p.name, p.scored])).toEqual([
      ["Best", null],
      ["Sat", 11],
      ["Hurt", null],
    ]);
    expect(got.noBench).toBe(false);
  });
});

/** The page over these leagues; `answers` says what each league's two lineups come to. */
function page(
  weeks: Record<string, LeagueWeek>,
  answers: (leagueId: string) => [number, unknown],
  more: Partial<YourPlayersProps> = {},
) {
  const asked: string[] = [];
  const fetch = (url: string) => {
    const id = /leagues\/(\d+)\/lineup\/matchup/.exec(url)![1]!;
    asked.push(id);
    const [status, body] = answers(id);
    return Promise.resolve({ status, ok: status === 200, json: () => Promise.resolve(body) });
  };
  const props: YourPlayersProps = {
    serverUrl: "https://example.test",
    token: "league-token-0123456789",
    fetch: fetch,
    storage: { getItem: () => null },
    now: () => 1000,
    leagues: [OFFICE, FAMILY, SCHOOL],
    weekOf: (of) => weeks[of.leagueId] ?? null,
    read: () => undefined,
    onBack: () => undefined,
    ...more,
  };
  return { asked, props, ...render(<YourPlayers {...props} />) };
}

const all = { "1": week(), "2": week(), "3": week() };
const fine = (id: string): [number, unknown] => [200, both("Mine", id === "2" ? "Mine" : "Foe")];

describe("the page", () => {
  it("asks once per league, lists them, and links each league's lineup", async () => {
    const first = page(all, fine);
    expect(await screen.findByText("Counted 3 of 3 leagues")).toBeTruthy();
    expect(first.asked).toEqual(["1", "2", "3"]);
    expect(screen.getByRole("heading", { name: "Both ways" })).toBeTruthy();
    const link = screen.getAllByRole("link", { name: "Office" })[0]!;
    expect(link.getAttribute("href")).toBe("#lineup/sleeper/1/me");
    expect(screen.getAllByRole("link", { name: "Family" })[0]!.getAttribute("href")).toBe(
      "#lineup/espn/2",
    );
    // Opened again within 5 minutes: nothing is asked.
    first.unmount();
    const again = page(all, fine);
    await screen.findByText("Counted 3 of 3 leagues");
    expect(again.asked).toEqual([]);
    again.unmount();
    const later = page(all, fine, { now: () => 1000 + KEEP_MS });
    await screen.findByText("Counted 3 of 3 leagues");
    expect(later.asked).toEqual(["1", "2", "3"]);
  });

  it.each([
    [null, "Your players show here after your draft."],
    [Date.UTC(2027, 7, 27, 18), /after your draft\. Your next draft is .*27/],
  ])("before any league drafts, says so and counts nothing (%s)", (draftAt, words) => {
    page({}, fine, { leagues: [], undrafted: { draftAt } });
    expect(screen.getByText(words)).toBeTruthy();
    expect(screen.queryByText(/Counted/)).toBeNull();
  });

  it("knows when no league has drafted, and the soonest draft", () => {
    const later = { ...OFFICE, undrafted: true, draftAt: 9000 };
    const soon = { ...FAMILY, undrafted: true, draftAt: 5000 };
    const past = { ...SCHOOL, undrafted: true, draftAt: 10 };
    expect(undraftedAll([later, soon, past], 1000)).toEqual({ draftAt: 5000 });
    expect(undraftedAll([past], 1000)).toEqual({ draftAt: null });
    expect(undraftedAll([later, OFFICE], 1000)).toBeUndefined();
    expect(undraftedAll([], 1000)).toBeUndefined();
  });

  it("with one league, counts no leagues and has no list to cheer for", async () => {
    page(all, fine, { leagues: [OFFICE] });
    expect(await screen.findByRole("heading", { name: "Starting" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "On your bench" })).toBeTruthy();
    // Nothing to open.
    expect(document.querySelector("details, summary")).toBeNull();
    expect(screen.queryByText(/Counted|Starts in|Bench in/)).toBeNull();
    expect(screen.queryByRole("heading", { name: "Cheer for" })).toBeNull();
  });

  it("says which league is missing and tries it again", async () => {
    let down = true;
    const read = vi.fn();
    const answers = (id: string): [number, unknown] => (id === "2" && down ? [500, {}] : fine(id));
    page(all, answers, { read });
    expect(await screen.findByText("Counted 2 of 3 leagues")).toBeTruthy();
    const said = screen.getByText("Family isn't counted: we couldn't read it.");
    down = false;
    fireEvent.click(within(said.parentElement!).getByRole("button"));
    expect(read).toHaveBeenCalledWith(FAMILY);
    expect(await screen.findByText("Counted 3 of 3 leagues")).toBeTruthy();
  });

  it("a league you joined without a team is not one that failed", async () => {
    page({ ...all, "2": { kind: "quiet", message: NO_TEAM } }, fine);
    expect(await screen.findByText("Counted 2 of 3 leagues")).toBeTruthy();
    expect(screen.queryByText(/isn't counted/)).toBeNull();
  });

  it("shows seven faces that play both ways, then how many more", async () => {
    const many = Array.from({ length: 12 }, (_, i) => `Man ${String.fromCharCode(65 + i)}`);
    const seats = (from: readonly string[], other: string) =>
      from.map((name) => ({ slot: "RB", mine: man(name), theirs: man(other) }));
    const mine = { ...both("Mine", "Foe"), seats: seats(many, "Foe") };
    const theirs = {
      ...both("Else", "Foe"),
      seats: many.map((name) => ({ slot: "RB", mine: man("Else"), theirs: man(name) })),
    };
    page(all, (id) => [200, id === "1" ? mine : theirs], { leagues: [OFFICE, FAMILY] });
    const card = (await screen.findByRole("heading", { name: "Both ways" })).closest("section")!;
    expect(within(card).getAllByRole("button")).toHaveLength(7);
    expect(within(card).getByText("5 more below")).toBeTruthy();
  });

  it("says so when every league fails", async () => {
    page(all, () => [500, {}]);
    expect(await screen.findByText("Counted 0 of 3 leagues")).toBeTruthy();
    expect(screen.getAllByText(/isn't counted/)).toHaveLength(3);
  });

  it("waits a minute after too many tries, then asks again", async () => {
    vi.useFakeTimers();
    let tries = 0;
    page(all, (id) => (tries++ === 0 ? [429, {}] : fine(id)));
    await vi.advanceTimersByTimeAsync(10);
    expect(screen.getByText("Too many tries. Checking again in a minute.")).toBeTruthy();
    await vi.advanceTimersByTimeAsync(BUSY_MS + 500);
    expect(screen.getByText("Counted 3 of 3 leagues")).toBeTruthy();
  });

  it("leaves out what has no week, and counts ten leagues at most", async () => {
    const leagues = Array.from({ length: 14 }, (_, i) => league(`${i + 1}`, `L${i + 1}`));
    const weeks: Record<string, LeagueWeek> = Object.fromEntries(
      leagues.map((of) => [of.leagueId, week({ opponent: null })]),
    );
    weeks["1"] = { kind: "over" };
    weeks["2"] = { kind: "quiet", message: BEFORE_WEEK_ONE };
    const got = page(weeks, fine, { leagues });
    await waitFor(() => expect(screen.getByText("Counted 8 of 14 leagues")).toBeTruthy());
    // No opponent: nothing more to ask.
    expect(got.asked).toEqual([]);
  });
});

describe("a row", () => {
  const rowFor = (name: string): HTMLElement =>
    screen
      .getAllByText(name)
      .map((el) => el.closest<HTMLElement>(".olp-row"))
      .find((el) => el !== null)!;

  it("one league: his points stand alone, and an expected number says proj", async () => {
    const game = {
      points: 17,
      against: 10,
      opponent: "DAL",
      state: "on",
      time: "Q3 4:12",
    } as const;
    const answer = lineups([
      on("Live", 2.2, {
        projected: 11.8,
        injury: "Questionable",
        game: { ...game, asOf: new Date().toISOString() },
      }),
      ahead("Later", 13.2, { injury: "Questionable" }),
      over("Done", 9.1),
      over("Chiefs D/ST", 5, { position: "DEF" }),
    ]);
    page(all, () => [200, answer], { leagues: [OFFICE] });
    await screen.findByRole("heading", { name: "Starting" });
    const live = rowFor("Live");
    expect(live.querySelector(".olp-points strong")!.textContent).toBe("2.2");
    expect(live.querySelector(".olp-points small")!.textContent).toBe("proj 11.8");
    expect(live.querySelector(".olp-held")!.textContent).toMatch(/KC 17-10 DAL · Q3 4:12/);
    // The tag is about a choice that has passed.
    expect(live.querySelector(".op-injury")).toBeNull();
    const later = rowFor("Later");
    expect(later.querySelector(".olp-points strong")).toBeNull();
    expect(later.querySelector(".olp-points")!.textContent).toBe("13.2 proj");
    expect(later.querySelector(".olp-held")!.textContent).toMatch(/^vs DAL · /);
    expect(later.querySelector(".op-injury")).not.toBeNull();
    expect(rowFor("Done").querySelector(".olp-points")!.textContent).toBe("9.1");
    expect(rowFor("Done").querySelector(".olp-held")!.textContent).toBe(" final");
    expect(rowFor("Chiefs D/ST").querySelector(".op-pos")!.textContent).toBe("DEF");
  });

  it("several leagues, two sites: one line says his game and where he is, and opens", async () => {
    const answers = (id: string): [number, unknown] => [
      200,
      id === "1"
        ? lineups([over("Him", 12.4)])
        : id === "2"
          ? lineups([over("Him", 15.1)])
          : lineups([over("Other", 1)], [over("Him", 14)], []),
    ];
    page(all, answers);
    await screen.findByText("Counted 3 of 3 leagues");
    const him = rowFor("Him");
    expect(him.querySelector(".olp-points")!.textContent).toBe("12.4 to 15.1");
    expect(him.querySelector("summary")!.textContent).toMatch(/final.*Starts in 2, bench in 1$/);
    expect(him.closest("section")!.querySelector("h2")!.textContent).toBe("Starting");
    expect(within(him).getAllByRole("link")).toHaveLength(3);
  });

  it("a player also against you says so, on his row and under Both ways", async () => {
    const answers = (id: string): [number, unknown] => [
      200,
      id === "1" ? lineups([over("Him", 5)]) : lineups([over("Mate", 1)], [], [over("Him", 5)]),
    ];
    page(all, answers, { leagues: [OFFICE, SCHOOL] });
    await screen.findByText("Counted 2 of 2 leagues");
    expect(rowFor("Him").querySelector("summary")!.textContent).toMatch(/Against you in 1$/);
    const both = screen.getByRole("heading", { name: "Both ways" }).closest("section")!;
    expect(within(both).getByRole("button", { name: "Him, player details" })).toBeTruthy();
  });

  it("a bye has no number, and one with no game known has no line", async () => {
    page(all, () => [200, lineups([man("Bye", { projected: 0 }), man("Plain")])], {
      leagues: [OFFICE],
    });
    await screen.findByRole("heading", { name: "Starting" });
    expect(rowFor("Bye").querySelector(".olp-held")!.textContent).toMatch(/Bye/);
    expect(rowFor("Bye").querySelector(".olp-points")).toBeNull();
    expect(rowFor("Plain").querySelector(".olp-held")).toBeNull();
  });

  it("says once that only the starters of a league are known", async () => {
    page({ "3": week({ opponent: null }) }, fine, { leagues: [SCHOOL] });
    expect(await screen.findAllByText("School: only your starters are counted.")).toHaveLength(1);
    expect(screen.queryByRole("heading", { name: "On your bench" })).toBeNull();
  });
});

describe("opening a player from the list", () => {
  /** The page with a fetch that also notes which player was asked for, and from where. */
  async function listed() {
    const paths: string[] = [];
    const fetch = (url: string) => {
      const path = new URL(url).pathname + new URL(url).search;
      paths.push(path);
      const id = /leagues\/(\d+)\/lineup\/matchup/.exec(path)?.[1];
      const [status, body] = id === undefined ? [404, {}] : fine(id);
      return Promise.resolve({ status, ok: status === 200, json: () => Promise.resolve(body) });
    };
    // The page has another league chosen than any in the list.
    const storage = {
      getItem: (key: string) =>
        key === "ontheclock.league.v1" ? '{"leagueId":"999999","username":"me"}' : null,
    };
    const got = page(all, fine, { fetch, storage, leagues: [FAMILY, OFFICE] });
    await screen.findByText("Counted 2 of 2 leagues");
    return { ...got, paths };
  }

  it("asks the league that has him, on its own site, from his picture or a short list", async () => {
    const { container, paths } = await listed();
    const heads = [...container.querySelectorAll<HTMLElement>(".olp-row .ot-tap")];
    expect(heads.length).toBeGreaterThan(0);
    expect(heads.every((tap) => tap.closest("summary") === null)).toBe(true);
    for (const tap of [heads[0]!, container.querySelector<HTMLElement>(".olp-short .ot-tap")!]) {
      fireEvent.click(tap);
      const id = tap.getAttribute("data-player")!;
      await waitFor(() => expect(paths.at(-1)).toContain(`/players/${id}`));
      const site = /^\/api\/v1\/(\w+)\/leagues\/(\d+)\//.exec(paths.at(-1)!)!;
      expect([
        ["espn", "2"],
        ["sleeper", "1"],
      ]).toContainEqual([site[1], site[2]]);
      fireEvent.click(await screen.findByRole("button", { name: "Close" }));
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    }
  });
});
