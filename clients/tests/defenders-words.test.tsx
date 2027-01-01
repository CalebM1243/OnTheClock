/** What the season and prep pages say in a league that starts individual defenders, on each
 * site (#1538): no 0 for a player we don't rate, and never another site's name. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type {
  CardMoveOut,
  LineupOut,
  TradeAnalysisOut,
  TradeLeagueOut,
  TradePlayerOut,
  TradeSideOut,
  TransactionCard,
} from "../src/core/api.gen";
import { defenderHole, unratedWords } from "../src/core/idp";
import { leaderboard, teamSeries } from "../src/league/insights";
import type { Platform } from "../src/league/load";
import { LineupView } from "../src/league/Lineup";
import { workOut } from "../src/league/this-week";
import { Result } from "../src/league/TradeAnswer";
import { TeamCard } from "../src/league/TradePicker";
import { Transactions } from "../src/league/Transactions";

afterEach(cleanup);

const words = (el: Element | null): string => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
const nothing = (): void => undefined;

describe("an empty defender spot", () => {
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
    holes: [{ slot: "LB", player: null, reason: "empty", fix: null }],
    changes: [],
    upside: null,
    closeCalls: [],
    best: [{ slot: "LB", player: null }],
    projectionsAt: "2026-11-08T11:00:00Z",
    rainPending: false,
  };

  it.each<[Platform, string]>([
    ["sleeper", "Pick a defender on Sleeper: we don't rate them."],
    ["espn", "Pick a defender on ESPN."],
  ])("names %s on This week and on Lineup", (site, said) => {
    const [job] = workOut({ kind: "ok", lineup: LINEUP }, null, site).jobs;
    expect(job?.notes).toEqual([said]);
    render(
      <LineupView
        lineup={LINEUP}
        now={Date.parse("2026-11-08T12:00:00Z")}
        onRefresh={nothing}
        platform={site}
        leagueId="1"
      />,
    );
    expect(words(document.querySelector(".otl-hole"))).toContain(said);
  });

  it("names no site when it isn't known", () => {
    expect(defenderHole(undefined)).toBe("Pick a defender on your league's site.");
  });
});

const player = (id: string, name: string, more: Partial<TradePlayerOut> = {}): TradePlayerOut => ({
  playerId: id,
  name,
  position: "RB",
  team: "PIT",
  injury: null,
  rosPoints: 153,
  ...more,
});
const WATT = player("9001", "T.J. Watt", { position: null, rosPoints: 0, unrated: true });
const BACK = player("1", "Bijan Robinson");

describe("a trade with a defender", () => {
  const team = {
    teamId: "1",
    label: "Mine",
    mine: true,
    record: "4-4",
    players: [BACK, WATT, player("2", "Hurt Back", { rosPoints: 0 })],
    reserve: [],
    taxi: [],
    tendency: null,
  };
  const league: TradeLeagueOut = {
    week: 9,
    weeksCounted: 6,
    teams: [team],
    projectionsAt: null,
    weeklySource: "sleeper",
    maxPlayers: 5,
    deadlineAt: null,
    deadlineWeek: null,
    keepsPlayers: false,
  };
  const card = (gives: readonly string[]) =>
    render(
      <TeamCard
        title="You give"
        league={league}
        team={team}
        exclude={null}
        gives={new Set(gives)}
        onTeam={nothing}
        onGives={nothing}
        onFind={null}
        named={null}
        fromStart={gives.length === 0}
        nothing={gives.length === 0}
        filled={0}
      />,
    ).container;

  it("lists him as not rated, and a rated player with 0 points as 0", () => {
    const tiles = [...card([]).querySelectorAll(".otl-trade-players > li")].map(words);
    expect(tiles).toHaveLength(3);
    expect(tiles[0]).toMatch(/Bijan Robinson RB 153$/);
    expect(tiles[1]).toMatch(/T\.J\. Watt not rated$/);
    expect(tiles[2]).toMatch(/Hurt Back RB 0$/);
  });

  it("says so once he is chosen", () => {
    const [back, watt] = [...card(["1", "9001"]).querySelectorAll(".otl-chosen > li")].map(words);
    expect(back).toContain("153 pts");
    expect(watt).toContain("not rated");
    expect(watt).not.toContain("pts");
  });

  const side = (teamId: string, gives: TradePlayerOut[], gets: TradePlayerOut[]): TradeSideOut => ({
    teamId,
    label: teamId === "1" ? "Mine" : "Rams",
    gives,
    gets,
    dropped: [],
    pointsGiven: 0,
    pointsGot: 0,
    pointsDelta: 0,
    lineupBefore: 0,
    lineupAfter: 0,
    lineupDelta: 0,
    value: 0,
    starts: [],
    weekly: [],
  });
  const result = (a: TradePlayerOut[], b: TradePlayerOut[], you: string | null = "1"): string => {
    const analysis: TradeAnalysisOut = {
      week: 9,
      weeksCounted: 6,
      projectionsAt: null,
      byesKnown: true,
      confidence: { favoured: "1", gap: 0, rate: 0.5 },
      sides: [side("1", a, b), side("2", b, a)],
    };
    render(
      <Result
        result={{ kind: "ok", analysis }}
        offers={{ offers: [], busy: false, problem: null } as never}
        mine={null}
        you={you}
        go={{ platform: "sleeper", leagueId: "1" }}
      />,
    );
    return words(document.body);
  };

  const why = "We don't rate T.J. Watt, so we can't say who this trade is better for.";
  const VERDICT = /%|coin flip|Better for you|Worse for you|About even/;

  it("is not judged, whether one or both players are a defender", () => {
    for (const [a, b] of [
      [[WATT], [BACK]],
      [[BACK], [WATT]],
      [
        [WATT, BACK],
        [player("3", "Cy Cole"), player("4", "Di Day")],
      ],
    ] as const) {
      const said = result([...a], [...b]);
      expect(said).toContain("Not judged");
      expect(said).toContain(why);
      expect(said).toContain("Without T.J. Watt");
      expect(said).not.toMatch(VERDICT);
      cleanup();
    }
  });

  it("shows no number when only defenders move, also between two other teams", () => {
    const other = { ...WATT, playerId: "9002", name: "Roquan Smith" };
    for (const you of ["1", null]) {
      const said = result([WATT], [other], you);
      expect(said).toContain("Not judged");
      expect(said).not.toMatch(VERDICT);
      expect(said).not.toContain("a week");
      expect(said).not.toContain("Without");
      cleanup();
    }
  });

  it("is answered as before where the site rates him (ESPN)", () => {
    const said = result([{ ...WATT, unrated: false }], [BACK]);
    expect(said).toContain("About even for you");
    expect(said).not.toContain("Not judged");
  });

  it("names both defenders, and says nothing in a trade without one", () => {
    const other = { ...WATT, playerId: "9002", name: "Roquan Smith" };
    const said = unratedWords(["Roquan Smith", "T.J. Watt"]);
    expect(said).toBe(
      "We don't rate Roquan Smith and T.J. Watt, so we can't say who this trade is better for.",
    );
    expect(result([WATT], [other])).toContain(said);
    cleanup();
    expect(result([BACK], [player("3", "Cy Cole")])).not.toContain("We don't rate");
  });
});

describe("a finished trade of defenders", () => {
  const move = (more: Partial<CardMoveOut>, got: string): CardMoveOut => ({
    kind: "trade",
    week: 4,
    winner: null,
    swing: 0,
    sides: [3, 5].map((team) => ({
      team,
      gets: [`${got} ${team}`],
      gives: [],
      gain: 0,
      weeks: 3,
      firstWeek: 4,
      getsPlayers: [],
      givesPlayers: [],
      trail: [],
      trailWeeks: [],
    })),
    ...more,
  });
  const CARD = {
    whatif: null,
    weeksGraded: 9,
    teamNames: {},
    readAt: null,
    luck: null,
    regret: null,
    profiles: [],
    teams: [],
    moves: [move({ unrated: true }, "Watt"), move({}, "Back")],
  } as unknown as TransactionCard;

  it("has no grade and no points; the even trade beside it keeps both", async () => {
    render(
      <Transactions
        serverUrl="https://example.test"
        fetch={() => Promise.resolve({ status: 200, json: () => Promise.resolve(CARD) })}
        token="league-token-0123456789"
        platform="sleeper"
        leagueId="1180208371531350016"
        onKey={nothing}
      />,
    );
    await screen.findByText("Not graded: only defenders changed teams");
    const [watt, back] = [...document.querySelectorAll(".otl-trade")].map(words);
    expect(watt).toContain("Watt 3");
    expect(watt).not.toMatch(/pts|Even trade|About even/);
    expect(back).toContain("About even so far (0.0 points)");
    expect(back).toContain("0.0 pts");
  });

  it("names what isn't counted when only some of the players are defenders", async () => {
    const mixed = move({ leftOut: ["T.J. Watt"] }, "Back");
    const counted = {
      ...mixed,
      sides: mixed.sides.map((s, i) => ({
        ...s,
        gets: i ? ["T.J. Watt"] : s.gets,
        gain: i ? -5 : 4,
      })),
    };
    const card = {
      ...CARD,
      moves: [counted],
      teams: [{ team: 3, trades: 0, waivers: 0, total: 0, moves: 1 }],
    };
    render(
      <Transactions
        serverUrl="https://example.test"
        fetch={() => Promise.resolve({ status: 200, json: () => Promise.resolve(card) })}
        token="league-token-0123456789"
        platform="sleeper"
        leagueId="1180208371531350016"
        onKey={nothing}
      />,
    );
    await screen.findByText("We don't rate T.J. Watt, so this trade has no winner.");
    const [trade] = [...document.querySelectorAll(".otl-trade")].map(words);
    expect(trade).toContain("Not graded");
    expect(trade).toContain("Back 3");
    expect(trade).toContain("+4.0 pts");
    // The side that got him has no figure: it would count him as nothing.
    expect(trade).not.toContain("5.0");
    expect(trade).not.toMatch(/won by|Even trade|only defenders/);
    expect(leaderboard(card).biggestTrade).toBeNull();
    expect(leaderboard(card).bestTrader).toBeNull();
    expect(leaderboard(card).worstTrader).toBeNull();
    expect(teamSeries(card)[0]?.values.every((v) => v === 0)).toBe(true);
  });

  it.each([{}, { picks: 1 }])("is not taken off the team totals a second time (%o)", (extra) => {
    // The server's totals leave a half-rated trade out, also one with picks in it.
    const half = move({ leftOut: ["T.J. Watt"], ...extra }, "Back");
    const sides = half.sides.map((s, i) => ({ ...s, gain: i ? 20 : -20 }));
    const card = {
      ...CARD,
      moves: [{ ...half, sides }],
      teams: [3, 5].map((team) => ({ team, trades: 0, waivers: 0, total: 0, moves: 1 })),
    };
    expect(leaderboard(card).bestTrader).toBeNull();
    expect(leaderboard(card).worstTrader).toBeNull();
  });

  it("is never the biggest trade gap", () => {
    const [watt] = CARD.moves;
    expect(leaderboard({ ...CARD, moves: [watt!] }).biggestTrade).toBeNull();
    const clear = { ...CARD.moves[1]!, swing: 20 };
    expect(leaderboard({ ...CARD, moves: [watt!, clear] }).biggestTrade).toBe(clear);
  });
});
