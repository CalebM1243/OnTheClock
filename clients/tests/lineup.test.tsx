import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut } from "../src/core/api.gen";
import { Lineup, LineupView, standingText } from "../src/league/Lineup";
import { chance } from "../src/league/lineup-words";
import { chanceChange, deadline } from "../src/league/move-row";
import { PicturesFrom } from "../src/league/pics";
import type { LeagueFetch } from "../src/league/load";
import { loadLineup, looksLikeLineup } from "../src/league/lineup-load";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";
const SERVER = "https://ontheclock.example";

function p(name: string, projected = 10, injury: string | null = null): LineupPlayerOut {
  const range = {
    low: 3,
    high: 18,
    locked: false,
    rain: false,
    counted: null,
  };
  return { playerId: name, name, position: "WR", team: "KC", injury, projected, ...range };
}

const LINEUP: LineupOut = {
  week: 9,
  team: "Little Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.31,
  oddsBest: 0.42,
  oddsIfTheyFix: null,
  pointsSet: 96.4,
  pointsBest: 110.2,
  weeklySource: "sleeper",
  opponentPoints: 118.6,
  holes: [
    {
      slot: "RB",
      player: p("Hurt Back", 0, "Out"),
      reason: "Out",
      fix: { start: p("Fresh Back"), sit: null, pointsChange: 10, oddsChange: 0.08, moves: [] },
    },
    { slot: "K", player: null, reason: "empty", fix: null },
  ],
  changes: [
    {
      start: p("Good One"),
      sit: p("Poor One"),
      pointsChange: 4,
      oddsChange: 0.03,
      moves: [{ player: p("Shifted"), slot: "SUPER_FLEX" }],
    },
  ],
  upside: {
    kind: "more upside",
    swap: {
      start: p("Wild Card"),
      sit: p("Steady"),
      pointsChange: -0.1,
      oddsChange: 0.007,
      moves: [],
    },
  },
  closeCalls: [
    { start: p("Near"), sit: p("Far"), pointsChange: -0.6, oddsChange: -0.005, moves: [] },
  ],
  best: [
    { slot: "SUPER_FLEX", player: p("Flexed", 12, "Questionable") },
    { slot: "K", player: null },
  ],
  projectionsAt: "2026-12-15T12:00:00Z",
  rainPending: false,
};

const QUIET: LineupOut = { ...LINEUP, holes: [], changes: [], upside: null, closeCalls: [] };
const NOW = Date.parse("2026-12-15T12:10:00Z");

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

/** The request counts below are of lineup reads: a spot nobody can fill also asks the
 * Waivers tab (tests/lineup-cover.test.tsx), which these don't look at. */
function lineupOnly(inner: LeagueFetch): LeagueFetch {
  return (url, init) =>
    url.includes("/waivers") ? Promise.resolve(answer(404)) : inner(url, init);
}

function view(lineup: LineupOut): string {
  const { container } = render(<LineupView lineup={lineup} now={NOW} onRefresh={() => {}} />);
  return container.textContent ?? "";
}

describe("player pictures on the Lineup tab", () => {
  it("puts a picture before each player in a change, a hole, and the best lineup", () => {
    const { container } = render(<LineupView lineup={LINEUP} now={NOW} onRefresh={() => {}} />);
    expect(container.querySelectorAll(".otl-row .op-pic").length).toBeGreaterThanOrEqual(4);
    expect(container.querySelector(".otl-hole .op-pic")).not.toBeNull();
    expect(container.querySelector(".otl-table .op-pic")).not.toBeNull();
    for (const pic of container.querySelectorAll(".op-pic")) {
      expect(pic.getAttribute("aria-hidden")).toBe("true");
    }
  });

  it("uses ESPN's small pictures in an ESPN league", () => {
    const { container } = render(
      <PicturesFrom platform="espn">
        <LineupView lineup={LINEUP} now={NOW} onRefresh={() => {}} />
      </PicturesFrom>,
    );
    expect(container.querySelector(".op-head")).toBeNull(); // test ids are names, not numbers
    expect(container.querySelector(".op-letters")).not.toBeNull();
    cleanup();
    const numbered = {
      ...LINEUP,
      best: [{ slot: "WR", player: { ...p("Num One"), playerId: "4262921" } }],
    };
    const espn = render(
      <PicturesFrom platform="espn">
        <LineupView lineup={numbered as LineupOut} now={NOW} onRefresh={() => {}} />
      </PicturesFrom>,
    );
    expect(espn.container.querySelector(".otl-table .op-head")?.getAttribute("src")).toContain(
      "espncdn.com/combiner/i?img=/i/headshots/nfl/players/full/4262921.png",
    );
  });
});

describe("the Auto-subs block", () => {
  const before = "2026-12-15T18:00:00Z";
  const pair = { starter: p("Starter", 12, "Questionable"), sub: p("Backup", 9), before };

  it("names the sub for each Questionable starter and where to set it", () => {
    const text = view({ ...LINEUP, autoSubs: [pair] });
    expect(text).toContain("Auto-subs");
    expect(text).toContain("Name Backup for Starter Questionable.");
    expect(text).toContain("If he's ruled out, Backup goes in by himself.");
    expect(text).toContain("Set this in Sleeper's phone app before ");
    expect(text).toContain("We can't see subs you've already named.");
  });

  it("shows nothing when the list is empty or left out, as in leagues without auto-subs", () => {
    expect(view(LINEUP)).not.toContain("Auto-subs");
    const { autoSubs: _left, ...without } = LINEUP;
    expect(view(without as LineupOut)).not.toContain("Auto-subs");
  });

  it("is one card with one line a pair, and the earliest kickoff for the deadline", () => {
    const later = {
      ...pair,
      starter: p("Second", 12, "Questionable"),
      before: "2026-12-15T21:00:00Z",
    };
    const { container } = render(
      <LineupView lineup={{ ...LINEUP, autoSubs: [later, pair] }} now={NOW} onRefresh={() => {}} />,
    );
    const card = container.querySelector("[aria-labelledby='otl-lineup-subs']");
    expect(card?.querySelectorAll("li")).toHaveLength(2);
    expect(card?.querySelectorAll(".otl-window")).toHaveLength(1);
    expect(card?.textContent).toContain("Starter");
  });
});

describe("the Lineup tab's words", () => {
  it("never calls a best ball team's set lineup the best one", () => {
    const text = view({ ...QUIET, bestBall: true });
    expect(text).toContain("Sleeper counts your best lineup by itself");
    expect(text).not.toContain("already has the most projected points");
  });

  it("says what a doubtful player counts for, beside the number shown", () => {
    const hurt = { ...p("Doubt", 14, "Questionable"), counted: 8.8 };
    const text = view({
      ...LINEUP,
      best: [{ slot: "WR", player: hurt }],
      changes: [
        { start: p("Sure", 12), sit: hurt, pointsChange: 3.2, oddsChange: null, moves: [] },
      ],
    });
    expect(text.match(/8\.8 pts, 14\.0 if he plays/g)).toHaveLength(1);
    expect(text.match(/8\.8/g)).toHaveLength(2);
    expect(text.match(/14\.0/g)).toHaveLength(2);
    expect(view(QUIET)).not.toContain("if he plays");
  });

  it("says a player is counted for less because of rain, and why, with the credit once", () => {
    const wet = { ...p("Wet", 18), counted: 16.2, rain: true };
    const both = { ...p("Both", 18, "Questionable"), counted: 10.2, rain: true };
    const text = view({
      ...LINEUP,
      best: [
        { slot: "WR", player: wet },
        { slot: "FLEX", player: both },
      ],
      changes: [],
      holes: [],
      closeCalls: [],
      upside: null,
    });
    expect(text).toContain("rain forecast, 18.0 if dry");
    expect(text).toContain("rain forecast, 18.0 if he plays and it's dry");
    expect(text).not.toMatch(/18\.0 if he plays(?! and)/);
    expect(text.match(/Rain is forecast at some games\./g)).toHaveLength(1);
    expect(text).toContain("10% less there and running backs 5% less. Forecast: NOAA.");
  });

  it("shows no rain note when nobody shown is marked down", () => {
    expect(view(LINEUP)).not.toContain("Rain is forecast");
    expect(view(LINEUP)).not.toContain("if dry");
  });

  it("never calls a chance certain", () => {
    expect([chance(0), chance(0.001), chance(0.58), chance(0.999), chance(1)]).toEqual([
      "0%",
      "under 1%",
      "58%",
      "over 99%",
      "100%",
    ]);
  });

  it("shows changes in the chance in points of percent", () => {
    expect(chanceChange(0.04)).toBe("win chance +4%");
    expect(chanceChange(-0.005)).toBe("win chance −0.5%");
    // Under half a point says nothing about the choice (issue #1530).
    expect(chanceChange(0.0001)).toBe("this week");
  });

  it.each([
    [0.001, "this week"],
    [-0.001, "this week"],
    [0.003, "this week"],
    [-0.0049, "this week"],
    [0.005, "win chance +0.5%"],
    [-0.005, "win chance −0.5%"],
    [0.007, "win chance +0.7%"],
    [-0.01, "win chance −1%"],
  ])("says %f as %s", (change, words) => {
    expect(chanceChange(change)).toBe(words);
  });

  it("writes a range below zero with a word, so the signs don't run together", () => {
    const kicker = { ...p("Cold Leg"), low: -4, high: 8 };
    const text = view({ ...QUIET, best: [{ slot: "K", player: kicker }] });
    expect(text).toContain("-4 to 8");
    expect(text).not.toContain("-4–8");
  });

  it("leads with the odds, then on a laptop the lineup, the other choices and what to do", () => {
    const text = view(LINEUP);
    const order = [
      "31% to win this week. 42% once you make the 2 lineup changes.",
      "Best lineup",
      "Close calls",
      "Take more upside",
      "Fix first",
      "Fix RB: Hurt Back",
      "Fill K: the spot is empty",
      "No one on your bench",
      "Changes to make",
    ].map((part) => text.indexOf(part));
    expect(order.every((at) => at >= 0)).toBe(true);
    expect(order).toEqual([...order].sort((a, b) => a - b));
    expect(text).toContain("SUPER FLEX");
    expect(text).toMatch(/Hurt Back (\S+ )*Out/);
    expect(text).toContain("changes your league only when you tap a button that says so");
    expect(text).toContain("Move Shifted to SUPER FLEX");
    expect(text).toContain("About these numbers · updated 10 min ago");
  });

  it("says so when no riskier pick helps and nothing needs changing", () => {
    const text = view(QUIET);
    expect(text).toContain("your best chance to win.");
    expect(text).toContain("already has the most projected points");
    expect(text).not.toContain("Fix first");
    expect(text).not.toContain("once you make");
  });

  it("says the lineup is fine when the swaps left are too small to act on", () => {
    const small = {
      start: p("Slight"),
      sit: p("Held"),
      pointsChange: 0.6,
      oddsChange: 0.004,
      moves: [],
    };
    const text = view({ ...QUIET, fine: true, closeCalls: [small], oddsIfTheyFix: 0.5 });
    expect(text).toContain("Your lineup is fine");
    expect(text).toContain("Swaps that add very little, or cost the least.");
    expect(text).toContain("50% if they fill their gap.");
    expect(text).not.toContain("already has the most projected points");
    expect(text).not.toContain("is also your best chance");
    expect(text).not.toContain("Changes to make");
  });

  it("names the safer swap and their gap", () => {
    const upside = { ...LINEUP.upside!, kind: "safer" as const };
    const text = view({ ...LINEUP, upside, oddsIfTheyFix: 0.28 });
    expect(text).toContain("Play it safer");
    expect(text).toContain("28% if both lineups are fixed.");
  });

  it("says changes stand alone only when there are several and one moves somebody", () => {
    const note = "Each change is worked out on its own";
    const [moved] = LINEUP.changes;
    const plain = { ...moved!, start: p("Other"), sit: p("Else"), moves: [] };
    expect(view(LINEUP)).not.toContain(note);
    expect(view({ ...LINEUP, changes: [plain, { ...plain, start: p("Third") }] })).not.toContain(
      note,
    );
    expect(view({ ...LINEUP, changes: [moved!, plain] })).toContain(note);
  });

  it("tells a knocked-out team so, with no lineup to set", () => {
    const reason = "Your team is out of this guillotine league, so there's no lineup to set.";
    const out: LineupOut = {
      ...QUIET,
      opponent: null,
      opponentPoints: null,
      oddsSet: null,
      oddsBest: null,
      oddsIfTheyFix: null,
      noOdds: reason,
      best: [],
    };
    const { container } = render(<LineupView lineup={out} now={NOW} onRefresh={() => {}} />);
    expect(container.textContent).toContain(reason);
    expect(container.textContent).not.toContain("projects");
    expect(container.textContent).not.toContain("most projected points");
    expect(container.querySelector("table")).toBeNull();
  });

  it("shows the score so far, who is locked and why a riskier player helps", () => {
    const played = { ...p("Early Back", 14.2), locked: true, scored: 14.2, low: 14.2, high: 14.2 };
    const live = {
      points: 14.2,
      opponentPoints: 38.2,
      left: 1,
      opponentLeft: 2,
      rough: true,
      unscored: false,
      ended: false,
      known: true,
      asOf: null,
    };
    const best = [{ slot: "RB", player: played }];
    const text = view({ ...LINEUP, live, best });
    expect(text).toMatch(/Behind by 24\.0Little Lambs14\.2.*Rams38\.2/);
    expect(text).toContain("1 of yours and 2 of theirs left.");
    expect(text).toContain("these odds are rough");
    expect(text).toContain("You trail by 24.0 with 1 of your players left.");
    expect(text).toContain("final");
  });

  it("says a starter who sat his game out didn't play", () => {
    const seat = (injury: string | null, scored: number) => {
      const done = { ...p("Early Back", 0), locked: true, scored, low: scored, high: scored };
      return view({ ...LINEUP, best: [{ slot: "RB", player: { ...done, injury } }] });
    };
    expect(seat("IR", 0)).toMatch(/Early Back\s+KC\s+didn't play/);
    expect(seat("Sus", 0)).toMatch(/Early Back\s+KC\s+didn't play/);
    // Hurt during the game, or a healthy player who never touched the ball: both played.
    expect(seat("Out", 3.1)).toMatch(/Early Back\s+KC\s+final/);
    expect(seat(null, 0)).toMatch(/Early Back\s+KC\s+final/);
  });

  it("says games began after the ESPN visit instead of drawing zeros", () => {
    const stale = {
      points: 0,
      opponentPoints: 0,
      left: 5,
      opponentLeft: 5,
      rough: false,
      unscored: true,
      ended: false,
      known: false,
      asOf: "2026-12-23T13:10:00Z",
    };
    const text = view({ ...LINEUP, live: stale });
    expect(text).toContain("Games have started since your league was last read on ESPN (");
    expect(text).toContain("so their scores aren't in these numbers. Open the league on ESPN");
    expect(text).not.toContain("So far");
    expect(text).toContain("5 of yours and 5 of theirs left.");
    expect(standingText(stale)).toBeNull();
  });

  it("says it on a phone in the tag and under About, not in the card (#1716)", () => {
    vi.stubGlobal("matchMedia", () => ({
      matches: false,
      addEventListener: () => {},
      removeEventListener: () => {},
    }));
    const live = {
      points: 14,
      opponentPoints: 9,
      left: 5,
      opponentLeft: 5,
      rough: false,
      unscored: true,
      ended: false,
      known: true,
      asOf: "2026-12-23T13:10:00Z",
    };
    view({ ...LINEUP, live });
    const card = document.querySelector(".otl-match")!;
    expect(card.querySelector(".otl-stage [aria-hidden]")?.textContent).toMatch(/^Scores from /);
    expect(card.textContent).not.toContain("The odds leave out");
    expect([...card.querySelectorAll("p")].map((p) => p.textContent).join()).not.toContain(
      "Games have started",
    );
    expect(document.body.textContent).toContain("Games have started since ESPN was read (");
    // Nothing had scored at the read: the same, in words that don't call them scores.
    cleanup();
    view({ ...LINEUP, live: { ...live, points: 0, opponentPoints: 0, known: false } });
    const tag = document.querySelector(".otl-match .otl-stage [aria-hidden]");
    expect(tag?.textContent).toMatch(/^Last read /);
    expect(document.body.textContent).toContain("Games have started since ESPN was read (");
    vi.unstubAllGlobals();
  });

  it("says games ended since the visit, with no margin beside the old scores", () => {
    const ended = {
      points: 31,
      opponentPoints: 32,
      left: 0,
      opponentLeft: 0,
      rough: false,
      unscored: false,
      ended: true,
      known: true,
      asOf: "2026-12-23T13:10:00Z",
    };
    const text = view({ ...LINEUP, live: ended });
    expect(text).toContain("Games have ended since your league was last read on ESPN (");
    expect(text).toContain("so their final scores aren't in these numbers");
    expect(text).toMatch(/Scores so farLittle Lambs31\.0.*Rams32\.0/);
    expect(standingText(ended)).toBeNull();
  });

  it("shows the scores known from an earlier visit, as of its time", () => {
    const some = {
      points: 14.2,
      opponentPoints: 9,
      left: 3,
      opponentLeft: 4,
      rough: false,
      unscored: true,
      ended: false,
      known: true,
      asOf: "2026-12-23T13:10:00Z",
    };
    const text = view({ ...LINEUP, live: some });
    expect(text).toMatch(/Scores so farLittle Lambs14\.2.*Rams9\.0/);
    expect(text).toContain("Games have started since your league was last read on ESPN");
  });

  it("words a lead, a tie and a league with no opponent", () => {
    const base = {
      points: 50,
      opponentPoints: 40,
      left: 2,
      opponentLeft: 1,
      rough: false,
      unscored: false,
      ended: false,
      known: true,
      asOf: null,
    };
    expect(standingText(base)).toBe("You lead by 10.0 with 2 of your players left.");
    expect(standingText({ ...base, opponentPoints: 50 })).toBe(
      "You're level with 2 of your players left.",
    );
    expect(standingText({ ...base, opponentPoints: null, opponentLeft: null })).toBeNull();
  });

  it("shows the reason there are no odds", () => {
    const text = view({
      ...QUIET,
      oddsSet: null,
      oddsBest: null,
      opponent: null,
      opponentPoints: null,
      startersKnown: false,
      noOdds: "No opponent this week.",
      notes: ["Your set lineup wasn't sent."],
    });
    expect(text).toContain("No opponent this week.");
    expect(text).toContain("Your set lineup wasn't sent.");
    expect(text).not.toContain("to win this week");
    expect(text).not.toContain("No riskier pick");
  });
});

const SURVIVING: LineupOut = {
  ...LINEUP,
  opponent: null,
  opponentPoints: null,
  oddsSet: null,
  oddsBest: null,
  survive: {
    teamsLeft: 3,
    lastWeek: false,
    chanceSet: 0.93,
    chanceBest: 0.97,
    chanceIfTheyFix: null,
    teams: [
      {
        team: "Rams",
        chanceOut: 0.64,
        mine: false,
        teamId: "1",
        points: null,
        projected: 100,
        left: null,
      },
      {
        team: "Bears",
        chanceOut: 0.29,
        mine: false,
        teamId: "1",
        points: null,
        projected: 100,
        left: null,
      },
      {
        team: "Little Lambs",
        chanceOut: 0.07,
        mine: true,
        teamId: "1",
        points: null,
        projected: 100,
        left: null,
      },
    ],
  },
};

describe("a guillotine league", () => {
  it("leads with survival and, on a laptop, who could go out before the lineup", () => {
    const text = view(SURVIVING);
    const order = [
      "93% to survive this week. 97% once you make the 2 lineup changes.",
      "Who could go out",
      "Little Lambs (you)",
      "Best lineup",
      "Close calls",
      "Take more upside",
      "Fix first",
      "can end your season",
      "survival chance +8%",
      "Changes to make",
      "survival chance +3%",
    ].map((part) => text.indexOf(part));
    expect(order.every((at) => at >= 0)).toBe(true);
    expect(order).toEqual([...order].sort((a, b) => a - b));
    expect(text).not.toContain("to win");
    expect(text).not.toContain("win chance");
    expect(document.querySelector(".otl-danger")).toBeTruthy();
  });

  it("words the safer swap and the no-swap line for survival", () => {
    const upside = { ...LINEUP.upside!, kind: "safer" as const };
    expect(view({ ...SURVIVING, upside })).toContain(
      "steadier player makes the lowest score less likely",
    );
    cleanup();
    expect(view({ ...SURVIVING, upside: null })).toContain("also your best chance to survive");
  });

  it("adds what happens if rivals fill their gaps", () => {
    const survive = { ...SURVIVING.survive!, chanceIfTheyFix: 0.9 };
    expect(view({ ...SURVIVING, survive })).toContain("90% if every lineup is fixed.");
    cleanup();
    expect(view({ ...SURVIVING, survive, holes: [], changes: [] })).toContain(
      "90% if rivals fill their gaps.",
    );
  });

  it("says so when only my team is left", () => {
    const survive = { ...SURVIVING.survive!, teamsLeft: 1 };
    const text = view({ ...SURVIVING, survive });
    expect(text).toContain("last team standing");
    expect(text).not.toContain("Who could go out");
    expect(text).not.toContain("No riskier pick");
  });
});

describe("the Lineup tab's data", () => {
  it("asks for the person's team on Sleeper only", async () => {
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      urls.push(url);
      return Promise.resolve(answer(200, LINEUP));
    };
    await loadLineup(fetch, SERVER, TOKEN, "sleeper", LEAGUE, "me");
    await loadLineup(fetch, SERVER, TOKEN, "espn", "123", null);
    expect(urls).toEqual([
      `${SERVER}/api/v1/sleeper/leagues/${LEAGUE}/lineup?user=me`,
      `${SERVER}/api/v1/espn/leagues/123/lineup`,
    ]);
  });

  it.each([
    [401, "needs-key"],
    [404, "problem"],
    [409, "stale"],
    [503, "problem"],
    [200, "problem"],
  ])("reads a %i answer it cannot show as %s", async (status, kind) => {
    const got = await loadLineup(
      () => Promise.resolve(answer(status, {})),
      SERVER,
      TOKEN,
      "sleeper",
      LEAGUE,
      "me",
    );
    expect(got.kind).toBe(kind);
  });

  it("knows a lineup answer", () => {
    expect(looksLikeLineup(LINEUP)).toBe(true);
    expect(looksLikeLineup(null)).toBe(false);
    expect(looksLikeLineup({ ...LINEUP, best: null })).toBe(false);
  });

  it("shows loading, then an error with a way to try again, then the lineup", async () => {
    let calls = 0;
    const fetch: LeagueFetch = () => {
      calls += 1;
      return Promise.resolve(calls === 1 ? answer(503) : answer(200, LINEUP));
    };
    render(
      <Lineup
        serverUrl={SERVER}
        fetch={lineupOnly(fetch)}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        username="me"
        now={() => NOW}
      />,
    );
    expect(screen.getByText("Working out your lineup…")).toBeTruthy();
    await waitFor(() => screen.getByRole("alert"));
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => screen.getByRole("heading", { name: "Week 9 lineup" }));
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() => expect(calls).toBe(3));
  });
});

describe("the rain forecast still being read", () => {
  it("says so, asks once more by itself, and shows the rain the second time", async () => {
    const wet = { ...p("Wet", 18), counted: 16.2, rain: true };
    const first = { ...LINEUP, rainPending: true };
    const second = { ...LINEUP, best: [{ slot: "WR", player: wet }] };
    let calls = 0;
    const fetch: LeagueFetch = () => {
      calls += 1;
      const body = calls === 1 ? first : second;
      // The second answer takes a while, as a real one does.
      return new Promise((resolve) =>
        setTimeout(() => resolve(answer(200, body)), calls === 1 ? 0 : 200),
      );
    };
    render(
      <Lineup
        serverUrl={SERVER}
        fetch={lineupOnly(fetch)}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        username="me"
        now={() => NOW}
        rainRetryMs={20}
      />,
    );
    await waitFor(() =>
      screen.getByText("Still reading the rain forecast. This page will update."),
    );
    await waitFor(() => expect(screen.getByText(/Rain is forecast at some games/)).toBeTruthy());
    expect(calls).toBe(2);
    expect(screen.queryByText(/Still reading the rain forecast/)).toBeNull();
  });

  it("asks only once more, even when it is still pending", async () => {
    let calls = 0;
    const fetch: LeagueFetch = () => {
      calls += 1;
      return Promise.resolve(answer(200, { ...LINEUP, rainPending: true }));
    };
    render(
      <Lineup
        serverUrl={SERVER}
        fetch={lineupOnly(fetch)}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        username="me"
        now={() => NOW}
        rainRetryMs={10}
      />,
    );
    await waitFor(() => expect(calls).toBe(2));
    await new Promise((r) => setTimeout(r, 100));
    expect(calls).toBe(2);
  });

  it("keeps the lineup on screen when the second ask fails, and says to refresh", async () => {
    let calls = 0;
    const fetch: LeagueFetch = () => {
      calls += 1;
      return Promise.resolve(
        calls === 1
          ? answer(200, { ...LINEUP, rainPending: true })
          : answer(503, { detail: "busy" }),
      );
    };
    render(
      <Lineup
        serverUrl={SERVER}
        fetch={lineupOnly(fetch)}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        username="me"
        now={() => NOW}
        rainRetryMs={10}
      />,
    );
    await waitFor(() => screen.getByRole("heading", { name: "Week 9 lineup" }));
    await waitFor(() => expect(calls).toBe(2));
    await waitFor(() =>
      screen.getByText(
        "The rain forecast isn't in yet, so this lineup leaves it out. Reload in a minute.",
      ),
    );
    expect(screen.getByRole("heading", { name: "Week 9 lineup" })).toBeTruthy();
    // The lost read is said out loud, with the time of the lineup that is still shown.
    expect(screen.getByRole("alert").textContent).toContain("Couldn't get a newer lineup.");
    expect(screen.queryByText("Working out your lineup…")).toBeNull();
  });

  it("never blanks the page for the second ask", async () => {
    let calls = 0;
    const shown: boolean[] = [];
    const fetch: LeagueFetch = () => {
      calls += 1;
      shown.push(screen.queryByText("Working out your lineup…") !== null);
      return Promise.resolve(answer(200, calls === 1 ? { ...LINEUP, rainPending: true } : LINEUP));
    };
    render(
      <Lineup
        serverUrl={SERVER}
        fetch={lineupOnly(fetch)}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        username="me"
        now={() => NOW}
        rainRetryMs={10}
      />,
    );
    await waitFor(() => expect(calls).toBe(2));
    expect(shown[1]).toBe(false);
  });

  it("shows nothing about it when the forecast is not pending", () => {
    expect(view(LINEUP)).not.toContain("Still reading the rain forecast");
  });
});

describe("by when", () => {
  const at = (name: string, kickoff: string): LineupPlayerOut => ({ ...p(name), kickoff });
  const early = "2026-12-27T18:00:00Z";
  const late = "2026-12-28T01:20:00Z";

  it("is the first kickoff that locks a player in the change", () => {
    expect(deadline([at("A", late), at("B", early), null])).toBe(early);
    expect(deadline([p("A"), null, at("B", "not a time")])).toBeNull();
  });

  it("is shown under each hole and change that has one", () => {
    const text = view({
      ...QUIET,
      holes: [
        {
          slot: "RB",
          player: at("Hurt", late),
          reason: "Out",
          fix: {
            start: at("Fresh", early),
            sit: null,
            pointsChange: 9,
            oddsChange: 0.1,
            moves: [],
          },
        },
      ],
      changes: [
        { start: at("Good", late), sit: p("Poor"), pointsChange: 2, oddsChange: 0.01, moves: [] },
      ],
    });
    expect(text.match(/Before (Sun|Mon) \d/g)).toHaveLength(2);
  });

  it("is left out when no kickoff is known", () => {
    expect(view(LINEUP)).not.toMatch(/Before \w{3}/);
  });

  it("names its date when the kickoff is more than 6 days off, and not before", () => {
    const lineup = {
      ...QUIET,
      changes: [
        { start: at("Good", early), sit: p("Poor"), pointsChange: 2, oddsChange: 0.01, moves: [] },
      ],
    };
    try {
      vi.useFakeTimers();
      vi.setSystemTime(Date.parse(early) - 8 * 86_400_000);
      expect(view(lineup)).toMatch(/Before \w{3}, \w{3} \d{1,2}, \d{1,2}:\d{2} [AP]M/);
      cleanup();
      vi.setSystemTime(Date.parse(early) - 3 * 86_400_000);
      expect(view(lineup)).toMatch(/Before \w{3} \d{1,2}:\d{2} [AP]M/);
    } finally {
      vi.useRealTimers();
    }
  });

  it("says when an ESPN lineup was read, and nothing of the kind for Sleeper", () => {
    const said = (platform: "espn" | "sleeper"): string =>
      render(<LineupView lineup={QUIET} platform={platform} now={NOW} onRefresh={() => {}} />)
        .container.textContent ?? "";
    expect(said("espn")).toMatch(/Your ESPN lineup as read (Mon|Tue) \d/);
    expect(said("sleeper")).not.toContain("as read");
  });

  it("says nothing of a lineup read when none was sent", () => {
    const lineup = { ...QUIET, startersKnown: false };
    const { container } = render(
      <LineupView lineup={lineup} platform="espn" now={NOW} onRefresh={() => {}} />,
    );
    expect(container.textContent).not.toContain("as read");
  });

  it("says it on the tab itself for an ESPN league", async () => {
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, QUIET));
    render(
      <Lineup
        serverUrl={SERVER}
        fetch={fetch}
        token={TOKEN}
        platform="espn"
        leagueId="11111111"
        username={null}
        now={() => NOW}
      />,
    );
    await waitFor(() => expect(screen.getByText(/Your ESPN lineup as read/)).toBeTruthy());
  });

  // The hour of 18:00Z on the 27th, in whatever zone the tests run.
  const clock = new Date(early).toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
  });
  const deadlineShown = (lineup: LineupOut): string =>
    /Before \w{3} ([^.]*?[AP]M)/.exec(view(lineup))?.[1] ?? "";

  it.each(["hurt", "fill"])("takes a hole's time from the %s player", (first) => {
    const hole = {
      slot: "RB",
      player: at("Hurt", first === "hurt" ? early : late),
      reason: "Out",
      fix: {
        start: at("Fill", first === "fill" ? early : late),
        sit: null,
        pointsChange: 9,
        oddsChange: 0.1,
        moves: [],
      },
    };
    expect(deadlineShown({ ...QUIET, holes: [hole] })).toBe(clock);
  });

  it.each(["start", "sit", "moved"])("takes a change's time from the %s player", (first) => {
    const when = (who: string): string => (who === first ? early : late);
    const change = {
      start: at("In", when("start")),
      sit: at("Out", when("sit")),
      pointsChange: 2,
      oddsChange: 0.01,
      moves: [{ player: at("Shift", when("moved")), slot: "FLEX" }],
    };
    expect(deadlineShown({ ...QUIET, changes: [change] })).toBe(clock);
  });
});

describe("how sure the lineup advice is", () => {
  const sure = (lineup: LineupOut, platform: "sleeper" | "espn"): string =>
    render(
      <LineupView lineup={lineup} platform={platform} now={NOW} onRefresh={() => {}} />,
    ).container.querySelector(".otl-sure")?.textContent ?? "";

  it("says tested, with the number, for a Sleeper league", () => {
    expect(sure(LINEUP, "sleeper")).toBe(
      "How sure: tested. About +0.7 points a week against competitive managers, if you check before every kickoff.",
    );
  });

  it("says only that the method gained on Sleeper for an ESPN league", () => {
    expect(sure(LINEUP, "espn")).toBe(
      "How sure: the same method gained about 0.7 points a week on Sleeper leagues. Not tested on ESPN leagues.",
    );
  });

  it.each([["own"], ["form"]])("makes no tested claim for stand-in numbers (%s)", (source) => {
    const text = sure({ ...LINEUP, weeklySource: source }, "sleeper");
    expect(text).toBe("How sure: estimates only.");
    cleanup();
    expect(sure({ ...LINEUP, weeklySource: source }, "espn")).toBe("How sure: estimates only.");
  });

  it("makes no tested claim for a guillotine league", () => {
    expect(sure(SURVIVING, "sleeper")).toBe("How sure: estimates only.");
  });

  // The server leaves `survive` out of the answer when there is none; it is never null.
  it.each([["sleeper"], ["espn"]] as const)(
    "says tested when the server leaves survive out (%s)",
    (platform) => {
      expect("survive" in LINEUP).toBe(false);
      expect(sure(LINEUP, platform)).not.toBe("How sure: estimates only.");
    },
  );

  it("is shown once, on the tab", async () => {
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, LINEUP));
    const { container } = render(
      <Lineup
        serverUrl={SERVER}
        fetch={fetch}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        username="me"
        now={() => NOW}
      />,
    );
    await waitFor(() => screen.getByRole("heading", { name: "Week 9 lineup" }));
    expect(container.querySelectorAll(".otl-sure")).toHaveLength(1);
  });
});

describe("an ESPN lineup a week behind", () => {
  const espn = (status: number) => {
    const fetch: LeagueFetch = () => Promise.resolve(answer(status, { detail: "x" }));
    return render(
      <Lineup
        serverUrl={SERVER}
        fetch={fetch}
        token={TOKEN}
        platform="espn"
        leagueId="11111111"
        username={null}
        now={() => NOW}
      />,
    );
  };

  it("is plain text with a quiet Look again button, not an alert", async () => {
    const { container } = espn(409);
    await waitFor(() => screen.getByRole("button", { name: "Look again" }));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(container.textContent).toContain("What we have of your league is from last week.");
    const open = screen.getByRole("link", { name: "Open my league on ESPN" });
    expect(open.getAttribute("href")).toContain("leagueId=11111111");
    expect(container.querySelector(".otd-problem")).toBeNull();
  });

  it("still shows a real failure in red", async () => {
    espn(500);
    await waitFor(() => screen.getByRole("alert"));
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("Look again asks the server again", async () => {
    let calls = 0;
    const fetch: LeagueFetch = () => {
      calls += 1;
      return Promise.resolve(calls === 1 ? answer(409) : answer(200, QUIET));
    };
    render(
      <Lineup
        serverUrl={SERVER}
        fetch={fetch}
        token={TOKEN}
        platform="espn"
        leagueId="11111111"
        username={null}
        now={() => NOW}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Look again" }));
    await waitFor(() => screen.getByRole("heading", { name: "Week 9 lineup" }));
  });
});

describe("when the server is switched off", () => {
  it("says it plainly on a first load too, with a way to try again", async () => {
    const fetch: LeagueFetch = () =>
      Promise.resolve(new Response("<html>Bad gateway</html>", { status: 502 }));
    render(
      <Lineup
        serverUrl={SERVER}
        fetch={lineupOnly(fetch)}
        token={TOKEN}
        platform="espn"
        leagueId={LEAGUE}
        username={null}
        now={() => NOW}
      />,
    );
    await waitFor(() => screen.getByRole("alert"));
    expect(screen.getByRole("alert").textContent).toContain("switched off or restarting");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});

describe("a lineup read that meets the host's answer later", () => {
  it("says the server is switched off, with the time of the lineup it keeps", async () => {
    let calls = 0;
    const fetch: LeagueFetch = () => {
      calls += 1;
      return Promise.resolve(
        calls === 1
          ? new Response(JSON.stringify({ ...LINEUP, rainPending: true }), { status: 200 })
          : new Response('{"status":"error","code":404,"message":"Application not found"}', {
              status: 404,
            }),
      );
    };
    render(
      <Lineup
        serverUrl={SERVER}
        fetch={lineupOnly(fetch)}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        username="me"
        now={() => NOW}
        rainRetryMs={10}
      />,
    );
    await waitFor(() => screen.getByRole("heading", { name: "Week 9 lineup" }));
    await waitFor(() => expect(calls).toBe(2));
    await waitFor(() => screen.getByRole("alert"));
    const said = screen.getByRole("alert").textContent ?? "";
    expect(said).toContain("switched off or restarting");
    expect(said).toContain("This one is from");
    expect(said).not.toContain("Couldn't get a newer lineup");
    expect(screen.getByRole("heading", { name: "Week 9 lineup" })).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/wasn't found|Open the league on ESPN/);
  });
});
