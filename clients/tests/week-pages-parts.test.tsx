/** The parts of This week, Lineup and Waivers a person acts on: the order of the jobs, the
 * odds in words, the final score and the ages of the numbers. Each of these could be broken
 * on purpose without another test noticing. */
import { cleanup, render, screen } from "@testing-library/preact";
import type { JSX } from "preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  Guillotine,
  LineupLiveOut,
  LineupOut,
  LineupPlayerOut,
  LineupSwapOut,
  WaiverAdvice,
  WaiverMove,
  WaiverPlayer,
} from "../src/core/api.gen";
import { LineupView } from "../src/league/Lineup";
import { resultText, stageOf } from "../src/league/matchup-words";
import { BYE_HEADING } from "../src/league/playoff-week";
import { irJobs, lineupJobs } from "../src/league/this-week";
import { ThisWeekView } from "../src/league/ThisWeek";
import { AdviceView } from "../src/league/Waivers";

afterEach(cleanup);

const NOW = Date.parse("2026-12-27T15:00:00Z");
const HOUR = 3_600_000;
const ago = (hours: number): string => new Date(NOW - hours * HOUR).toISOString();
const nothing = (): undefined => undefined;

const lp = (name: string): LineupPlayerOut => ({
  playerId: name,
  name,
  position: "RB",
  team: "KC",
  injury: null,
  projected: 10,
  low: 3,
  high: 18,
  locked: false,
  rain: false,
  counted: null,
});
const swap = (start: string | null, sit: string | null, moves: string[] = []): LineupSwapOut => ({
  start: start === null ? null : lp(start),
  sit: sit === null ? null : lp(sit),
  pointsChange: 3.4,
  oddsChange: 0.02,
  moves: moves.map((name) => ({ player: lp(name), slot: "FLEX" })),
});
const LINEUP: LineupOut = {
  week: 16,
  team: "Little Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.65,
  oddsBest: 0.68,
  oddsIfTheyFix: null,
  pointsSet: 96.4,
  pointsBest: 110.2,
  weeklySource: "sleeper",
  opponentPoints: 118.6,
  holes: [],
  changes: [swap("Good One", "Poor One")],
  upside: null,
  closeCalls: [],
  best: [{ slot: "RB", player: lp("Good One") }],
  projectionsAt: ago(1),
  rainPending: false,
};
const wp = (name: string, more: Partial<WaiverPlayer> = {}): WaiverPlayer => ({
  playerId: name,
  name,
  position: "WR",
  team: "KC",
  injury: null,
  perGame: 10,
  updatedAt: null,
  statusChanged: false,
  averaged: false,
  counted: null,
  projected: 11.5,
  ...more,
});
const move = (add: WaiverPlayer, more: Partial<WaiverMove> = {}): WaiverMove => ({
  add,
  drop: wp("Ben Bench"),
  after: [],
  dropStarts: false,
  bid: null,
  overLimit: null,
  weeksLeft: null,
  gain: 8.25,
  toIr: null,
  fromNextWeek: false,
  addable: null,
  ...more,
});
const ADVICE: WaiverAdvice = {
  played: [],
  lookAgain: null,
  guillotine: null,
  season: 2026,
  week: 16,
  budgetLeft: null,
  projectionsAt: ago(1),
  starters: [],
  roster: [],
  moves: [move(wp("Cal Pickup"))],
  streams: [],
  linesAt: null,
  injuriesAt: null,
  hasDefenders: false,
  weeklySource: "sleeper",
  smallMoves: false,
  wednesdayForecast: false,
  lockHold: "",
  keepsPlayers: false,
  trendingAt: null,
  newsWindow: null,
  refreshSeconds: null,
  alerts: [],
  irReturns: [],
  resting: [],
  trending: [],
};
const BACK = { player: wp("Ira Healed"), drop: null, toIr: null, noRoom: false };

/** What a page says, and its headings and lists in order. */
function shown(page: JSX.Element): string {
  cleanup();
  return (render(page).container.textContent ?? "").replace(/\s+/g, " ");
}
const lineupPage = (more: Partial<LineupOut>): string =>
  shown(<LineupView lineup={{ ...LINEUP, ...more }} now={NOW} onRefresh={nothing} />);
const waiversPage = (more: Partial<WaiverAdvice>): string =>
  shown(<AdviceView advice={{ ...ADVICE, ...more }} now={NOW} onRefresh={nothing} />);
const weekPage = (lineup: Partial<LineupOut>, advice: Partial<WaiverAdvice>): string =>
  shown(
    <ThisWeekView
      lineup={{ kind: "ok", lineup: { ...LINEUP, ...lineup } }}
      advice={{ kind: "ok", advice: { ...ADVICE, ...advice } }}
      platform="sleeper"
      leagueId="1180208371531350016"
      onOpen={nothing}
      onAgain={nothing}
      now={NOW}
    />,
  );
/** The jobs' lists with the group headings and the link to the site, in page order. */
const order = (): string[] =>
  [...document.querySelectorAll(".otl-group, .otl-jobs, .otl-week .otl-go")].map((part) =>
    part.className === "otl-jobs" ? "rows" : (part.textContent ?? "").trim(),
  );

describe("the jobs on This week", () => {
  it("names each group, with one button to the site, after the last job", () => {
    weekPage({}, { irReturns: [BACK] });
    const link = "Open Sleeper";
    const three = "3 changes to makeOpen Sleeper";
    expect(order()).toEqual(["rows", "Your lineup", "rows", "Pickups", "rows", three]);
    weekPage({ changes: [] }, { irReturns: [BACK] });
    const two = "2 changes to makeOpen Sleeper";
    expect(order()).toEqual(["rows", "Pickups", "rows", two]);
    weekPage({}, { moves: [] });
    expect(order()).toEqual(["rows", link]);
  });

  it("puts one button under the last thing to do, on each of the three tabs", () => {
    const go = { platform: "sleeper" as const, leagueId: "1180208371531350016" };
    const den = wp("Denver Broncos", { position: "DEF" });
    const stream = {
      add: den,
      addPoints: 9,
      addable: "now" as const,
      bid: null,
      current: null,
      currentPoints: 0,
      drop: null,
      needsDrop: false,
    };
    const swaps = { streams: [stream], linesAt: ago(1) };
    const screenIs = (size: "phone" | "wide"): void => {
      vi.stubGlobal("matchMedia", () => ({
        matches: size === "wide",
        addEventListener: nothing,
        removeEventListener: nothing,
      }));
    };
    /** The rows and the buttons of a page, in its order. */
    const parts = (page: JSX.Element): string => {
      shown(page);
      const all = document.querySelectorAll("[data-row], .otl-swap, .otl-row, .otl-go");
      return [...all]
        .filter((part) => part.parentElement?.closest("[data-row], .otl-swap, .otl-row") === null)
        .map((part) => (part.matches(".otl-go") ? "go" : "row"))
        .join(" ");
    };
    const waivers = (more: Partial<WaiverAdvice>): string =>
      parts(<AdviceView advice={{ ...ADVICE, ...more }} now={NOW} onRefresh={nothing} go={go} />);
    const lineup = (more: Partial<LineupOut>): string =>
      parts(<LineupView lineup={{ ...LINEUP, ...more }} now={NOW} onRefresh={nothing} {...go} />);
    const move = ADVICE.moves[0]!;
    screenIs("phone");
    expect(waivers({})).toBe("row go");
    expect(waivers(swaps)).toBe("row row go");
    expect(waivers({ ...swaps, moves: [] })).toBe("row go");
    expect(waivers({ moves: [] })).toBe("");
    expect(waivers({ moves: [{ ...move, addable: "no" }] })).toBe("row");
    // With a second column the defense stands beside the moves, and the button under them.
    screenIs("wide");
    expect(waivers(swaps)).toBe("row go row");
    vi.unstubAllGlobals();
    const pair = { starter: lp("Doubt"), sub: lp("Sub"), before: null };
    expect(lineup({})).toBe("row go");
    expect(lineup({ autoSubs: [pair] } as unknown as Partial<LineupOut>)).toBe("row row go");
    expect(lineup({ changes: [] })).toBe("");
  });

  it("counts only what can be done today", () => {
    const move = ADVICE.moves[0]!;
    const later = { ...move, add: wp("Later One"), addable: "no" as const };
    expect(weekPage({}, { moves: [move, later] })).toContain("2 changes to makeOpen Sleeper");
    expect(weekPage({}, { moves: [later] })).not.toMatch(/\d changes? to make/);
    expect(weekPage({}, { moves: [later] })).toContain("Open Sleeper");
    expect(weekPage({ changes: [] }, { moves: [later] })).not.toContain("Open Sleeper");
  });

  it("never says there is nothing to do while a job of any kind is listed", () => {
    const calm = "Nothing to do right now.";
    expect(weekPage({ changes: [] }, { moves: [] })).toContain(calm);
    expect(weekPage({ changes: [] }, { moves: [], irReturns: [BACK] })).not.toContain(calm);
    expect(weekPage({ changes: [] }, {})).not.toContain(calm);
    // One of each: the counts must not cancel out.
    expect(weekPage({}, { moves: [], irReturns: [BACK] })).not.toContain(calm);
  });

  it("leads with the one who sits, or who moves, when nobody comes in", () => {
    const jobs = (change: LineupSwapOut) => lineupJobs({ ...LINEUP, changes: [change] }, null);
    expect(jobs(swap(null, "Poor One", ["Mover"]))).toMatchObject([
      {
        first: { text: "Sit Poor One", player: { name: "Poor One" } },
        notes: ["Move Mover to FLEX"],
      },
    ]);
    expect(jobs(swap(null, null, ["Mover"]))).toMatchObject([
      { first: { text: "Move Mover to FLEX", player: { name: "Mover" } }, notes: [] },
    ]);
  });

  it("shows whom to move or drop to make room for a player back from injury", () => {
    const FULL = "You can't add anyone until this is done";
    const [stash, bench] = [wp("Stu Stash"), wp("Ben Bench")];
    const rows = irJobs({
      ...ADVICE,
      irReturns: [
        { ...BACK, toIr: stash, drop: bench },
        { ...BACK, drop: bench },
        { ...BACK, drop: BACK.player },
        { ...BACK, drop: bench, noRoom: true },
      ],
    });
    expect(rows.map(({ first, second, notes }) => [first.text, second?.text, notes[0]])).toEqual([
      ["Move Ira Healed out of IR", "Move Stu Stash to IR to make room", FULL],
      ["Move Ira Healed out of IR", "Drop Ben Bench to make room", FULL],
      ["Drop Ira Healed", undefined, FULL],
      ["Move Ira Healed out of IR", "Your roster is full: choose who goes yourself", FULL],
    ]);
  });
});

describe("the odds in words on the Lineup tab", () => {
  const theirs = { oddsIfTheyFix: 0.61 };
  const hole = { slot: "QB", player: null, reason: "", fix: null };

  it("says what the other side filling its gap would do to your chance", () => {
    const gap = "61% if they fill their gap.";
    // The changes are made first in that number, so it says so (issue #1625).
    expect(lineupPage(theirs)).toContain("61% if both lineups are fixed.");
    expect(lineupPage({ ...theirs, changes: [], holes: [hole] })).toContain(gap);
    expect(lineupPage({ ...theirs, changes: [] })).toContain(gap);
    expect(lineupPage({})).not.toContain("their gap");
    expect(lineupPage({ ...theirs, oddsSet: null, oddsBest: null })).not.toContain("their gap");
  });

  it("says the same of a guillotine league, until one team is left", () => {
    const survive = {
      teamsLeft: 2,
      lastWeek: false,
      chanceSet: 0.5,
      chanceBest: 0.6,
      chanceIfTheyFix: 0.55,
    };
    const left = (more: object): string =>
      lineupPage({ opponent: null, survive: { ...survive, teams: [], ...more } });
    expect(left({})).toContain("55% if every lineup is fixed.");
    expect(left({})).toContain("the lowest of 2 scores is out");
    expect(left({ chanceIfTheyFix: null })).not.toContain("their gaps");
    expect(left({ teamsLeft: 1 })).not.toContain("their gaps");
    expect(left({ teamsLeft: 1 })).toContain("You're the last team standing.");
  });

  it("gives the reason in place of odds, and the points of a lineup that is known", () => {
    const why = "No opponent this week.";
    const none = { oddsSet: null, oddsBest: null, noOdds: why };
    expect(lineupPage(none)).toContain(`${why}Your lineup as set projects 96.4.`);
    expect(lineupPage({ ...none, best: [], changes: [] })).not.toContain("as set projects");
    expect(lineupPage({ noOdds: why })).not.toContain(why);
  });

  it("says no riskier pick helps only when there is a chance to raise and none offered", () => {
    const words = "No riskier pick helps this week";
    expect(lineupPage({})).toContain(`${words}: the best projected lineup is also your best`);
    expect(lineupPage({ fine: true })).toContain(`${words}.`);
    expect(lineupPage({ oddsSet: null, oddsBest: null })).not.toContain(words);
    const upside = { kind: "safer" as const, swap: swap("Steady", "Wild Card") };
    expect(lineupPage({ upside })).not.toContain(words);
  });

  it("warns under the matchup of old projections only", () => {
    const warned = (hours: number): boolean => {
      const said = /Projections [^.]*\./;
      lineupPage({ projectionsAt: ago(hours) });
      return [...document.querySelectorAll(".otl-note")].some((p) =>
        said.test(p.textContent ?? ""),
      );
    };
    expect(warned(1)).toBe(false);
    expect(warned(72)).toBe(true);
  });
});

describe("what stands where", () => {
  const columnOf = (heading: string): string[] =>
    screen
      .queryAllByRole("heading", { name: heading })
      .map((found) => found.closest('[class^="otl-lineup-"], [class^="otl-wv-"]')?.className ?? "");

  it("shows the close calls once, below the lineup", () => {
    const closeCalls = [swap("Near Miss", "Good One")];
    const holes = [{ slot: "QB", player: null, reason: "", fix: null }];
    lineupPage({ closeCalls });
    expect(columnOf("Close calls")).toEqual(["otl-lineup-low"]);
    lineupPage({ closeCalls, changes: [], holes });
    expect(columnOf("Close calls")).toEqual(["otl-lineup-low"]);
    lineupPage({ closeCalls, holes });
    expect(columnOf("Close calls")).toEqual(["otl-lineup-low"]);
    lineupPage({ closeCalls, changes: [] });
    expect(columnOf("Close calls")).toEqual(["otl-lineup-low"]);
    lineupPage({ closeCalls, changes: [], best: [] });
    expect(columnOf("Close calls")).toEqual([]);
  });

  it("puts player news above the moves only when there is some", () => {
    const newsIn = (alerts: WaiverAdvice["alerts"]): string[] => {
      waiversPage({ alerts });
      return [...columnOf("Also checked"), ...columnOf("Player news")];
    };
    expect(newsIn([])).toEqual(["otl-wv-right"]);
    const alert: WaiverAdvice["alerts"][number] = {
      action: "watch",
      adds: null,
      inLineup: true,
      inSetLineup: true,
      inactivesOut: false,
      kind: "injury",
      overLimit: null,
      player: wp("Hurt One", { injury: "Questionable" }),
      pointsAtStake: 4,
      replacement: null,
      started: false,
      weeks: 1,
    };
    expect(newsIn([alert])).toEqual(["otl-wv-head"]);
  });

  it("leads a lineup change with the one who sits when nobody comes in", () => {
    lineupPage({ changes: [swap(null, "Poor One", ["Mover"])] });
    const row = document.querySelector(".otl-swap")?.textContent ?? "";
    expect(row).toContain("Sit Poor One");
    expect(row).toContain("Move Mover to FLEX");
    expect(row).not.toContain("Start");
  });
});

describe("the score of the week", () => {
  const live = (more: Partial<LineupLiveOut>): LineupOut => ({
    ...LINEUP,
    live: {
      asOf: null,
      ended: false,
      known: true,
      left: 0,
      opponentLeft: 0,
      opponentPoints: 100,
      points: 105.8,
      rough: false,
      unscored: false,
      ...more,
    },
  });

  it("is final only when both sides have nobody left to play", () => {
    expect(stageOf(live({}))).toBe("final");
    expect(stageOf(live({ left: 1 }))).toBe("live");
    expect(stageOf(live({ opponentLeft: 1 }))).toBe("live");
    expect(stageOf({ ...live({}), opponent: null })).toBe("live");
    expect(stageOf(live({ ended: true }))).toBe("read");
    expect(stageOf(LINEUP)).toBe("before");
  });

  it.each([
    [105.8, "You won by 5.8."],
    [94.2, "You lost by 5.8."],
    [100, "You tied."],
    [100.02, "You won by 0.02."],
    [99.98, "You lost by 0.02."],
  ])("says who won at %d to 100", (points, words) => {
    expect(resultText(live({ points }))).toBe(words);
  });

  it("says no result before the end or without the other score", () => {
    expect(resultText(live({ left: 1 }))).toBeNull();
    expect(resultText(live({ opponentPoints: null }))).toBeNull();
  });

  it("shows the projection beside a score while games are on, and not once they are over", () => {
    const under = (lineup: LineupOut): (string | null)[] => {
      lineupPage(lineup);
      return [...document.querySelectorAll(".otl-mside")].map(
        (side) => side.querySelector(".otl-mside-under")?.textContent ?? null,
      );
    };
    expect(under(LINEUP)).toEqual(["projected", "projected"]);
    expect(under(live({ left: 1 }))).toEqual([
      expect.stringMatching(/^projected \d+\.\d$/),
      "projected 118.6",
    ]);
    expect(under(live({}))).toEqual([null, null]);
    expect(document.querySelectorAll('.otl-mside[data-you="true"]')).toHaveLength(1);
  });
});

describe("the Waivers tab", () => {
  const team = { budgetLeft: null, waiverRank: null };
  const guillotine = (more: Partial<Guillotine>): Guillotine => ({
    finalWeek: 17,
    out: [],
    outWeek: null,
    over: false,
    teams: [
      { ...team, teamId: 1, name: "Little Lambs", mine: true },
      { ...team, teamId: 2, name: "Rams", mine: false },
    ],
    teamsOut: 3,
    usesFaab: false,
    weeksLeft: 2,
    youAreOut: false,
    ...more,
  });
  /** Which column the table of teams is in. */
  const tableIn = (more: Partial<Guillotine>): string | undefined => {
    waiversPage({ guillotine: guillotine(more) });
    const columns = ".otl-wv-head, .otl-wv-left, .otl-wv-right";
    return screen.getAllByText(/Rams/)[0]?.closest(columns)?.className;
  };

  it("puts a guillotine league's teams first once you are out or it is over", () => {
    expect(tableIn({})).toBe("otl-wv-right");
    expect(tableIn({ over: true })).toBe("otl-wv-head");
    expect(tableIn({ youAreOut: true, outWeek: 9 })).toBe("otl-wv-head");
  });

  it("gives a knocked-out team no moves", () => {
    const words = waiversPage({ guillotine: guillotine({ youAreOut: true, outWeek: 9 }) });
    expect(words).not.toContain("waiver moves");
  });

  it("marks an added player's projection as old after a week, not before", () => {
    const adding = (hours: number | null): string =>
      waiversPage({
        moves: [move(wp("Cal Pickup", { updatedAt: hours === null ? null : ago(hours) }))],
      });
    expect(adding(8 * 24)).toContain("Old projection");
    expect(adding(6 * 24)).not.toContain("Old projection");
    expect(adding(null)).not.toContain("Old projection");
    expect(adding(null)).not.toContain("Sleeper's projection for Cal Pickup");
    expect(adding(48)).toContain("Sleeper's projection for Cal Pickup");
  });

  it("says why a pickup's points come later", () => {
    const later = (projected: number): string =>
      waiversPage({ moves: [move(wp("Cal Pickup", { projected }), { fromNextWeek: true })] });
    expect(later(0)).toContain("nothing expected from Cal Pickup this week");
    expect(later(9)).toContain("Cal Pickup's game has started");
  });

  it("says the projections' age at the top only when they are old, and when it is unknown", () => {
    const tags = (projectionsAt: string): string => {
      waiversPage({ projectionsAt });
      return document.querySelector(".otl-heading-tags")?.textContent ?? "";
    };
    expect(tags(ago(1))).toBe("");
    expect(tags(ago(72))).toContain("old");
    expect(waiversPage({ projectionsAt: "" })).toContain("Projection age unknown.");
    expect(waiversPage({})).not.toContain("Projection age unknown.");
  });

  it("lists the roster with position and team where they are known", () => {
    waiversPage({
      roster: [wp("Known"), wp("Nowhere", { team: null, position: null, projected: 0 })],
    });
    const rows = [...document.querySelectorAll(".otl-wv-roster li")].map((row) =>
      [...row.querySelectorAll(".op-meta span")].map((part) => part.textContent),
    );
    expect(rows).toEqual([["WR", "KC"], []]);
  });
});

describe("a playoff week off", () => {
  const off: LineupOut = {
    ...LINEUP,
    playoffs: { round: "semifinals", state: "bye", lastWeek: false },
  };
  const page = (lineup: LineupOut): string =>
    render(<LineupView lineup={lineup} now={NOW} onRefresh={nothing} />).container.textContent ??
    "";

  it("lists the lineup changes as a choice on Lineup", () => {
    expect(page(off)).toContain(BYE_HEADING);
    cleanup();
    expect(page(LINEUP)).not.toContain(BYE_HEADING);
    cleanup();
    expect(page({ ...off, changes: [] })).not.toContain(BYE_HEADING);
  });

  it("does not call them something to do now on This week", () => {
    const week = (lineup: LineupOut): string =>
      render(
        <ThisWeekView
          lineup={{ kind: "ok", lineup }}
          advice={{ kind: "ok", advice: { ...ADVICE, moves: [] } }}
          platform="sleeper"
          leagueId="1180208371531350016"
          onOpen={nothing}
          onAgain={nothing}
          now={NOW}
        />,
      ).container.textContent ?? "";
    expect(week(off)).toContain(BYE_HEADING);
    expect(screen.queryByRole("heading", { name: /Do now/ })).toBeNull();
    cleanup();
    expect(week(LINEUP)).not.toContain(BYE_HEADING);
    expect(screen.getByRole("heading", { name: "Do now, week 16" })).toBeTruthy();
  });
});
