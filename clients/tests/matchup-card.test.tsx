/** The matchup card on This week, its states, and the one-line form of "how sure are we". */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut } from "../src/core/api.gen";
import { howSureText, type Sureness } from "../src/league/HowSure";
import { WEEK_CSS } from "../src/league/week.styles";
import { MatchupCard } from "../src/league/MatchupCard";
import {
  barChances,
  leftLine,
  oddsSentence,
  resultText,
  stageOf,
} from "../src/league/matchup-words";

afterEach(cleanup);

const player: LineupPlayerOut = {
  playerId: "p1",
  name: "Good One",
  position: "RB",
  team: "KC",
  injury: null,
  projected: 10,
  low: 3,
  high: 18,
  counted: null,
};

const BASE: LineupOut = {
  week: 16,
  team: "Little Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.49,
  oddsBest: 0.52,
  oddsIfTheyFix: null,
  pointsSet: 96.4,
  pointsBest: 110.2,
  weeklySource: "sleeper",
  opponentPoints: 118.6,
  holes: [],
  changes: [],
  upside: null,
  closeCalls: [],
  best: [{ slot: "RB", player }],
  closeCallsNote: undefined,
  projectionsAt: null,
} as unknown as LineupOut;

const card = (lineup: LineupOut, changes = 1) =>
  render(<MatchupCard lineup={lineup} changes={changes} />);
const bar = () => document.querySelector(".otl-chance");

describe("the matchup card", () => {
  it("names both sides with their projections, and the chance now and after the change", () => {
    card(BASE);
    expect(screen.getByText("Week 16")).toBeTruthy();
    expect(screen.getByText("Little Lambs")).toBeTruthy();
    expect(screen.getByText("Rams")).toBeTruthy();
    expect(screen.getByText("96.4")).toBeTruthy();
    expect(screen.getByText("118.6")).toBeTruthy();
    expect(document.querySelector(".otl-odds-line")?.textContent).toBe(
      "49% to win this week. 52% once you make the lineup change.",
    );
    expect(bar()?.getAttribute("aria-hidden")).toBe("true");
    expect(document.querySelector(".otl-chance-gain")).not.toBeNull();
  });

  it("has no bar gain when the change does not raise the chance", () => {
    card({ ...BASE, oddsBest: 0.49 });
    expect(document.querySelector(".otl-chance-gain")).toBeNull();
    card({ ...BASE, oddsBest: 0.4 });
    expect(barChances({ ...BASE, oddsBest: 0.4 })).toEqual({ now: 0.49, best: 0.49 });
  });

  it("leaves out the opponent and never prints null when there is none", () => {
    card({ ...BASE, opponent: null, opponentPoints: null });
    expect(document.body.textContent).not.toMatch(/null|vs/);
    expect(screen.getByText("Little Lambs")).toBeTruthy();
  });

  it("shows no bar and no odds line when there are no odds (noOdds)", () => {
    card({ ...BASE, oddsSet: null, oddsBest: null, noOdds: "No odds this week." });
    expect(bar()).toBeNull();
    expect(document.querySelector(".otl-odds-line")).toBeNull();
    expect(document.body.textContent).not.toMatch(/null|NaN/);
  });

  it("speaks of surviving in a guillotine league, and shows nothing with one team left", () => {
    const survive = (teamsLeft: number) =>
      ({
        ...BASE,
        survive: {
          chanceSet: 0.8,
          chanceBest: 0.9,
          chanceIfTheyFix: null,
          teams: [],
          teamsLeft,
          lastWeek: false,
        },
        opponent: null,
      }) as LineupOut;
    card(survive(6));
    expect(document.querySelector(".otl-odds-line")?.textContent).toBe(
      "80% to survive this week. 90% once you make the lineup change.",
    );
    cleanup();
    card(survive(1));
    expect(bar()).toBeNull();
    expect(oddsSentence(survive(1), 1)).toBeNull();
  });

  it("shows no points and no bar for a knocked-out team", () => {
    card({ ...BASE, best: [], oddsSet: null, oddsBest: null, opponent: null }, 0);
    expect(bar()).toBeNull();
    expect(document.querySelector(".otl-mside-pts")).toBeNull();
    expect(screen.getByText("Little Lambs")).toBeTruthy();
  });

  it("shows no projections when the set lineup is unknown", () => {
    card({ ...BASE, startersKnown: false });
    expect(document.querySelector(".otl-mside-pts")).toBeNull();
  });

  it("shows the score so far once games have started", () => {
    card({
      ...BASE,
      live: {
        known: true,
        points: 42.5,
        opponentPoints: 30,
        left: 3,
        opponentLeft: 2,
        ended: false,
        unscored: false,
        rough: false,
        asOf: null,
      },
    });
    const big = [...document.querySelectorAll(".otl-mside-pts")].map((n) => n.textContent);
    expect(big).toEqual(["42.5", "30.0"]);
    expect(document.querySelector(".otl-stage")?.textContent).toBe("Live. You lead by 12.5");
    expect(document.querySelector(".otl-mside-under")?.textContent).toMatch(/^projected /);
  });

  it("says who won, with no chance left to draw, once nobody is left to play", () => {
    const live = {
      known: true,
      points: 138.7,
      opponentPoints: 132.9,
      left: 0,
      opponentLeft: 0,
      ended: false,
      unscored: false,
      rough: false,
      asOf: null,
    };
    card({ ...BASE, live });
    expect(document.querySelector(".otl-stage")?.textContent).toBe("Final");
    expect(document.querySelector(".otl-odds-line")?.textContent).toBe("You won by 5.8.");
    expect(document.querySelector(".otl-match")?.getAttribute("data-won")).toBe("true");
    expect(document.querySelector(".otl-chance")).toBeNull();
    const text = (points: number): string | null =>
      resultText({ ...BASE, live: { ...live, points } });
    expect(text(132.9)).toBe("You tied.");
    expect(text(132.88)).toBe("You lost by 0.02.");
    // An older ESPN read may miss the end of a game: no result from it.
    expect(resultText({ ...BASE, live: { ...live, ended: true } })).toBeNull();
    expect(stageOf({ ...BASE, live: { ...live, opponentLeft: 1 } })).toBe("live");
    // A two-week matchup: the first week's scores decide nothing.
    const long = { ...BASE, live, noOdds: "This matchup lasts two weeks.", oddsSet: null };
    expect(stageOf(long)).toBe("read");
    expect(resultText(long)).toBeNull();
  });

  it("is not final while a ruled-out starter's game is still to come", () => {
    // Monday, 6:30 PM: he trails, his last starter was just ruled out, and a free agent
    // could still take the spot. "Final. You lost" would tell him to give up.
    const live = {
      known: true,
      points: 100.2,
      opponentPoints: 104,
      left: 0,
      opponentLeft: 0,
      ended: false,
      unscored: false,
      rough: false,
      asOf: null,
    };
    const out = { ...player, injury: "Out", projected: 0 };
    const hole = (starter: LineupPlayerOut | null) => ({
      slot: "RB",
      player: starter,
      reason: "Out",
      fix: null,
    });
    const waiting: LineupOut = {
      ...BASE,
      live,
      oddsSet: 0,
      oddsBest: 0,
      holes: [hole({ ...out, kickoff: "2026-12-29T01:15:00Z" })],
    };
    expect(stageOf(waiting)).toBe("live");
    expect(resultText(waiting)).toBeNull();
    card(waiting, 0);
    expect(document.querySelector(".otl-stage")?.textContent).toBe("Live. Behind by 3.8");
    expect(document.body.textContent).not.toContain("You lost");
    // His game has begun (the server drops him), his team has no game, or the spot is empty
    // after the last game: nothing is left to change.
    for (const holes of [[], [hole(out)], [hole(null)]])
      expect(resultText({ ...waiting, holes })).toBe("You lost by 3.8.");
    // The other side: they trail, and a bench player of theirs can still go in.
    const ahead = { ...waiting, holes: [], live: { ...live, points: 110 } };
    expect(stageOf({ ...ahead, oddsIfTheyFix: 0.7 })).toBe("live");
    expect(resultText({ ...ahead, oddsIfTheyFix: 0.7 })).toBeNull();
    expect(resultText({ ...ahead, oddsIfTheyFix: null })).toBe("You won by 6.0.");
  });

  it("writes 0%, 100%, ties and sure things without a false certainty", () => {
    expect(oddsSentence({ ...BASE, oddsSet: 0, oddsBest: 0 }, 0)).toBe("0% to win this week.");
    expect(oddsSentence({ ...BASE, oddsSet: 1, oddsBest: 1 }, 0)).toBe("100% to win this week.");
    expect(oddsSentence({ ...BASE, oddsSet: 0.999, oddsBest: 0.999 }, 0)).toBe(
      "Over 99% to win this week.",
    );
    expect(barChances({ ...BASE, oddsSet: 0, oddsBest: 0 })).toEqual({ now: 0, best: 0 });
    expect(barChances({ ...BASE, oddsSet: 1, oddsBest: 1 })).toEqual({ now: 1, best: 1 });
    // A tie in the projections: both sides show the same number.
    card({ ...BASE, pointsSet: 100, opponentPoints: 100 });
    expect(screen.getAllByText("100.0")).toHaveLength(2);
  });

  it("gives a team name two lines, and cuts a longer one rather than widening the page", () => {
    card({ ...BASE, team: "A".repeat(80) });
    expect(document.querySelector(".otl-mside-name")?.textContent).toHaveLength(80);
    expect(WEEK_CSS).toMatch(/\.otl-mside-name \{[^}]*-webkit-line-clamp: 2/);
    expect(WEEK_CSS).toMatch(/\.otl-mside-name \{[^}]*overflow-wrap: anywhere/);
  });
});

describe("how sure are we: one sentence for each case", () => {
  const cases: [string, Sureness, RegExp][] = [
    [
      "lineup, Sleeper",
      { tab: "lineup", platform: "sleeper", guillotine: false, weeklySource: "sleeper" },
      /^How sure: tested\./,
    ],
    [
      "lineup, ESPN",
      { tab: "lineup", platform: "espn", guillotine: false, weeklySource: "sleeper" },
      /Not tested on ESPN leagues/,
    ],
    [
      "lineup, own numbers",
      { tab: "lineup", platform: "sleeper", guillotine: false, weeklySource: "own" },
      /^How sure: estimates only\.$/,
    ],
    [
      "lineup, season averages",
      { tab: "lineup", platform: "espn", guillotine: false, weeklySource: "form" },
      /^How sure: estimates only\.$/,
    ],
    [
      "lineup, guillotine",
      { tab: "lineup", platform: "sleeper", guillotine: true, weeklySource: "sleeper" },
      /^How sure: estimates only\.$/,
    ],
    ["pickups", { tab: "waivers", lateBid: false }, /^How sure: not proven/],
    ["pickups with a late bid", { tab: "waivers", lateBid: true }, /made-up leagues and replayed/],
  ];
  it.each(cases)("%s", (_name, what, open) => {
    expect(howSureText(what)).toMatch(open);
  });
});

describe("a near-certain chance", () => {
  it("starts each sentence with a capital and keeps the whole number bold", () => {
    const lineup = { ...BASE, oddsSet: 0.004, oddsBest: 0.996 };
    expect(oddsSentence(lineup, 2)).toBe(
      "Under 1% to win this week. Over 99% once you make the 2 lineup changes.",
    );
    const { container } = render(<MatchupCard lineup={lineup} changes={2} />);
    expect(container.querySelector(".otl-odds-line strong")?.textContent).toBe("Under 1%");
  });
});

describe("a gap in their lineup", () => {
  it("is said under the chance, which it leaves too high", () => {
    card({ ...BASE, oddsIfTheyFix: 0.38 }, 0);
    screen.getByText("38% if they fill their gap.");
  });

  it("covers a guillotine league's teams", () => {
    const survive = {
      teamsLeft: 9,
      lastWeek: false,
      chanceSet: 0.9,
      chanceBest: 0.9,
      chanceIfTheyFix: 0.8,
      teams: [],
    };
    card({ ...BASE, survive }, 0);
    screen.getByText("80% if rivals fill their gaps.");
  });
});

describe("before the first kickoff", () => {
  it("says once that the numbers are projections", () => {
    render(<MatchupCard lineup={BASE} changes={0} />);
    expect(document.querySelector(".otl-match-proj")?.textContent).toContain("projected");
  });
});

describe("who is still to play", () => {
  const live = (over: object) =>
    ({
      ...BASE,
      live: {
        known: true,
        points: 12.2,
        opponentPoints: 31.8,
        left: 8,
        opponentLeft: 8,
        ended: false,
        unscored: false,
        rough: true,
        asOf: null,
        ...over,
      },
    }) as LineupOut;
  const line = () => document.querySelector(".otl-left");

  it.each([
    ["both sides playing", {}, "8 of yours and 8 of theirs left."],
    ["theirs done", { left: 3, opponentLeft: 0 }, "They are done. 3 of yours left."],
    ["yours done", { left: 0, opponentLeft: 2 }, "You are done. 2 of theirs left."],
    ["no opponent, or a guillotine league", { opponentLeft: null }, "8 of yours left."],
    ["an older ESPN read", { unscored: true }, "8 of yours and 8 of theirs left."],
  ])("%s", (_, over, text) => {
    card(live(over));
    expect(line()?.textContent).toBe(text);
    expect(document.querySelector(".otl-mside-under")?.textContent).toBe("projected 96.4");
  });

  it("goes once the week is over", () => {
    card(live({ left: 0, opponentLeft: 0 }));
    expect(line()).toBeNull();
    expect(leftLine(live({ left: 0, opponentLeft: null }))).toBe("");
  });

  it("is not there before the first kickoff", () => {
    card(BASE);
    expect(line()).toBeNull();
  });

  it("leaves the projection out where there is none, never null", () => {
    card({ ...live({}), opponentPoints: null });
    expect(document.querySelectorAll(".otl-mside-under").length).toBe(1);
    cleanup();
    card({ ...live({}), startersKnown: false });
    expect(document.querySelector(".otl-mside-under")).toBeNull();
    expect(document.body.textContent).not.toMatch(/null|NaN/);
  });
});

describe("before the first kickoff", () => {
  it("says once that the numbers are projections", () => {
    render(<MatchupCard lineup={BASE} changes={0} />);
    expect(document.querySelector(".otl-match-proj")?.textContent).toContain("projected");
  });
});

describe("who is ahead while games are on", () => {
  const at = (points: number, opponentPoints: number | null, more = {}): LineupOut =>
    ({
      ...BASE,
      live: { known: true, points, opponentPoints, left: 3, opponentLeft: 2, ...more },
    }) as unknown as LineupOut;
  const ahead = () => document.querySelector(".otl-match")?.getAttribute("data-ahead");
  const tag = () => document.querySelector(".otl-stage")?.textContent;

  it("is said with the points, and lights the card only for you", () => {
    card(at(70.7, 68.9));
    expect([tag(), ahead()]).toEqual(["Live. You lead by 1.8", "true"]);
    cleanup();
    card(at(60, 68.9));
    expect([tag(), ahead()]).toEqual(["Live. Behind by 8.9", "false"]);
  });

  it("is a tie when both show the same", () => {
    card(at(68.9, 68.9));
    expect([tag(), ahead()]).toEqual(["Live. Tied", null]);
    cleanup();
    card(at(60.04, 59.96));
    expect([tag(), ahead()]).toEqual(["Live. Tied", null]);
    cleanup();
    card(at(60.06, 59.94));
    expect([tag(), ahead()]).toEqual(["Live. You lead by 0.2", "true"]);
  });

  it("is not said before a point, without their score, or of an older read", () => {
    card(at(0, 0));
    expect([tag(), ahead()]).toEqual(["Live", null]);
    cleanup();
    card(at(20, null));
    expect([tag(), ahead()]).toEqual(["Live", null]);
    cleanup();
    card(at(20, 10, { ended: true }));
    expect([tag(), ahead()]).toEqual(["Scores so far", null]);
  });
});

describe("who is still to play, by name (#1718)", () => {
  /** The line with the spaces that keep a name whole as plain ones. */
  const line = (lineup: LineupOut): string => leftLine(lineup).replaceAll("\u00a0", " ");
  const who = (...names: string[]) => names.map((name) => ({ name, position: "WR" }));
  const at = (yours: string[], theirs: string[] | null, best = BASE.best): LineupOut => ({
    ...BASE,
    best,
    live: {
      points: 90,
      opponentPoints: 87,
      left: yours.length,
      opponentLeft: theirs === null ? null : theirs.length,
      leftNames: who(...yours),
      ...(theirs === null ? {} : { opponentLeftNames: who(...theirs) }),
      rough: false,
      unscored: false,
      ended: false,
      known: true,
      asOf: null,
    },
  });

  it("names both sides once three or fewer are left on each", () => {
    expect(line(at(["Jameson Williams"], ["Jahmyr Gibbs", "Jake Bates"]))).toBe(
      "Still to play: J. Williams. Theirs: J. Gibbs, J. Bates.",
    );
    expect(line(at(["A One", "B Two", "C Three"], ["D Four", "E Five", "F Six"]))).toBe(
      "Still to play: A. One, B. Two, C. Three. Theirs: D. Four, E. Five, F. Six.",
    );
  });

  it("says which side is done, and names the other", () => {
    expect(line(at(["Jameson Williams"], []))).toBe("They are done. Still to play: J. Williams.");
    expect(line(at([], ["Kenneth Walker Jr."]))).toBe(
      "You are done. Theirs still to play: K. Walker Jr.",
    );
    expect(line(at(["Jake Bates"], null))).toBe("Still to play: J. Bates.");
    expect(line(at([], []))).toBe("");
  });

  it("counts when a side has more than three, or a name is missing", () => {
    const four = at(["A One", "B Two", "C Three", "D Four"], ["E Five"]);
    expect(line(four)).toBe("4 of yours and 1 of theirs left.");
    const short = at(["A One"], ["E Five"]);
    const live = { ...short.live!, opponentLeft: 2 };
    expect(line({ ...short, live })).toBe("1 of yours and 2 of theirs left.");
  });
});

describe("an older ESPN read on a phone (#1716)", () => {
  const stale: LineupOut = {
    ...BASE,
    live: {
      points: 14,
      opponentPoints: 9,
      left: 5,
      opponentLeft: 5,
      rough: false,
      unscored: true,
      ended: false,
      known: true,
      asOf: "2026-12-26T19:20:00Z",
    },
  };

  // happy-dom's window is a laptop's; a phone's matches no width.
  const screenIs = (wide: boolean): void => {
    vi.stubGlobal("matchMedia", () => ({
      matches: wide,
      addEventListener: () => {},
      removeEventListener: () => {},
    }));
  };
  beforeEach(() => screenIs(false));
  afterEach(() => vi.unstubAllGlobals());

  it("leaves a wide screen as it was", () => {
    screenIs(true);
    card(stale);
    expect(document.querySelector(".otl-stage")?.textContent).toBe("Scores so far");
  });

  it("says it in the stage tag, with the whole sentence only read out", () => {
    card(stale);
    const tag = document.querySelector(".otl-stage")!;
    expect(tag.querySelector("[aria-hidden]")?.textContent).toMatch(/^Scores from \w/);
    expect(tag.querySelector(".ot-sr")?.textContent).toContain("Games have started since");
    expect(document.querySelector(".otl-match p.otl-note:not(.otl-left)")).toBeNull();
  });

  it("says it before anything had scored at the read, without calling them scores", () => {
    card({ ...stale, live: { ...stale.live!, points: 0, opponentPoints: 0, known: false } });
    const tag = document.querySelector(".otl-stage")!;
    expect(tag.querySelector("[aria-hidden]")?.textContent).toMatch(/^Last read \w/);
    expect(tag.querySelector(".ot-sr")?.textContent).toContain("Games have started since");
  });

  it("says older scores without a time", () => {
    card({ ...stale, live: { ...stale.live!, asOf: null } });
    expect(document.querySelector(".otl-stage [aria-hidden]")?.textContent).toBe("Older scores");
  });

  it("changes nothing while the scores are current", () => {
    card({ ...stale, live: { ...stale.live!, unscored: false } });
    expect(document.body.textContent).not.toContain("Scores from");
    expect(document.body.textContent).not.toContain("Games have started");
  });
});
