/** A league whose commissioner has pickups or trades switched off (issue #1565): no League tab
 * tells anyone to add a player, and what is not about pickups stays. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type {
  LineupOut,
  TradeLeagueOut,
  WaiverAdvice,
  WaiverAlert,
  WaiverMove,
  WaiverPlayer,
} from "../src/core/api.gen";
import { coverTexts } from "../src/league/cover";
import { ThisWeekView } from "../src/league/ThisWeek";
import { AdviceView } from "../src/league/Waivers";
import { deadlineNotice } from "../src/league/TradeAnalyzer";
import { nothingToDo, workOut } from "../src/league/this-week";

afterEach(cleanup);

const man = (name: string, extra: Partial<WaiverPlayer> = {}): WaiverPlayer => ({
  playerId: name,
  name,
  position: "RB",
  team: "KC",
  injury: null,
  perGame: 12,
  updatedAt: null,
  statusChanged: false,
  averaged: false,
  counted: null,
  projected: 12,
  ...extra,
});

const HURT = man("Sore Knee", { injury: "Out", projected: 0 });

const MOVE: WaiverMove = {
  add: man("Fresh Legs"),
  drop: man("Last Man"),
  after: [],
  dropStarts: false,
  bid: 7,
  overLimit: null,
  weeksLeft: null,
  gain: 6,
  toIr: null,
  fromNextWeek: false,
  addable: "now",
};

const OUT_ALERT: WaiverAlert = {
  kind: "injury",
  player: HURT,
  inLineup: true,
  inSetLineup: true,
  pointsAtStake: 9,
  weeks: 3,
  action: "replace",
  replacement: MOVE,
  adds: null,
  overLimit: null,
  started: false,
  inactivesOut: false,
};

const ADVICE: WaiverAdvice = {
  played: [],
  lookAgain: null,
  guillotine: null,
  season: 2026,
  week: 16,
  budgetLeft: null,
  projectionsAt: null,
  starters: [HURT.playerId],
  roster: [HURT, man("Steady Back")],
  moves: [MOVE],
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
  alerts: [OUT_ALERT],
  irReturns: [],
  resting: [],
  trending: [],
};

const LINEUP = {
  week: 16,
  team: "Little Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.4,
  oddsBest: 0.4,
  oddsIfTheyFix: null,
  pointsSet: 90,
  pointsBest: 90,
  weeklySource: "sleeper",
  opponentPoints: 100,
  holes: [{ slot: "RB", player: null, reason: "empty", fix: null }],
  changes: [],
  upside: null,
  closeCalls: [],
  best: [
    {
      slot: "RB",
      player: {
        playerId: "Good One",
        name: "Good One",
        position: "RB",
        team: "KC",
        injury: null,
        projected: 12,
        low: 5,
        high: 20,
        counted: null,
        locked: false,
        rain: false,
        kickoff: "2026-12-27T18:00:00Z",
      },
    },
  ],
  projectionsAt: "2026-12-27T12:00:00Z",
  rainPending: false,
} as LineupOut;

const PICKUP_WORDS = /\b(add|claim|free|pickup|waivers? (run|rank)|bid)\b/i;
const text = (): string => document.body.textContent ?? "";

const OFF: WaiverAdvice = {
  ...ADVICE,
  addsOff: true,
  moves: [],
  alerts: [{ ...OUT_ALERT, replacement: null }],
};

const waivers = (advice: WaiverAdvice): void =>
  void render(
    <AdviceView
      advice={advice}
      now={0}
      onRefresh={() => undefined}
      go={{ platform: "sleeper", leagueId: "1180208371531350016" }}
    />,
  );

describe("the Waivers tab", () => {
  it("says pickups are off, and keeps the news and the roster", () => {
    waivers(OFF);
    expect(
      screen.getByRole("heading", { name: "Your league has pickups switched off" }),
    ).toBeTruthy();
    expect(text()).toContain("Your commissioner can turn pickups back on in Sleeper.");
    expect(text()).toContain(HURT.name);
    expect(text()).toContain("Your roster, projected points this week");
    expect(text().replace("pickups switched off", "")).not.toMatch(PICKUP_WORDS);
    expect(document.querySelector(".otl-go")).toBeNull();
    expect(text()).not.toMatch(/all season/i);
  });

  it("in a league that keeps its players, says over the moves what they count", () => {
    const line = /This league keeps its players\. These moves count this season only/;
    waivers({ ...ADVICE, alerts: [], keepsPlayers: true });
    expect(text()).toMatch(line);
    expect(text().search(line)).toBeLessThan(text().indexOf(MOVE.add.name ?? "?"));
    cleanup();
    for (const quiet of [ADVICE, { ...ADVICE, keepsPlayers: true, moves: [] }]) {
      waivers(quiet);
      expect(text()).not.toMatch(line);
      cleanup();
    }
  });

  it("says a defender is not rated, never 0.0", () => {
    const linebacker = { ...HURT, playerId: "9001", name: "Andrew Backer", projected: 0 };
    waivers({ ...OFF, alerts: [], roster: [{ ...linebacker, position: "LB", unrated: true }] });
    expect(text()).toContain("Andrew Backer");
    expect(text()).toContain("not rated");
    expect(text()).not.toContain("0.0");
  });

  it("says only that there is no injury news on a quiet week", () => {
    waivers({ ...OFF, alerts: [] });
    expect(text()).toContain("No injury news on your roster.");
    expect(text()).not.toMatch(/rising|worth a claim/);
  });

  it("still asks to take a player out of injured reserve, without naming pickups", () => {
    const back = { player: HURT, drop: null, toIr: null, noRoom: false };
    waivers({ ...OFF, irReturns: [back] });
    expect(text()).toContain(`Move ${HURT.name} out of IR. He may not stay there.`);
    expect(text()).not.toContain("add anyone");
  });

  it("shows a guillotine league's teams without money or waiver rank", () => {
    const league = {
      weeksLeft: 3,
      finalWeek: 17,
      youAreOut: false,
      outWeek: null,
      over: false,
      usesFaab: true,
      teamsOut: 9,
      out: [],
      teams: [{ teamId: "1", name: "Gravy", mine: true, budgetLeft: 40, waiverRank: 2 }],
    } as unknown as NonNullable<WaiverAdvice["guillotine"]>;
    waivers({ ...OFF, guillotine: league });
    expect(screen.getByRole("heading", { name: "The teams still in" })).toBeTruthy();
    expect(text()).not.toMatch(/\$40|Waiver rank|Money left/);
  });

  it("is as it was in a league with pickups", () => {
    waivers(ADVICE);
    expect(text()).toContain("waiver moves");
    expect(text()).not.toContain("switched off");
  });
});

describe("This week", () => {
  const week = (lineup: LineupOut, advice: WaiverAdvice): void =>
    void render(
      <ThisWeekView
        lineup={{ kind: "ok", lineup }}
        advice={{ kind: "ok", advice }}
        platform="sleeper"
        leagueId="1180208371531350016"
        onOpen={() => undefined}
        onAgain={() => undefined}
        now={0}
      />,
    );

  it("has nothing to do where only a pickup would be left", () => {
    week({ ...LINEUP, holes: [], changes: [] }, OFF);
    expect(text()).toContain("Nothing to do right now.");
    expect(text()).not.toMatch(PICKUP_WORDS);
  });

  it("shows no heading over nothing when the drop is all there is to do", () => {
    const overRoster = { count: 1, drop: [], ir: [], taxi: [], pickupsOnly: false };
    week({ ...LINEUP, holes: [], changes: [], overRoster }, OFF);
    expect(text()).not.toContain("Nothing to do right now.");
    expect(document.querySelector("#otl-week-title")?.className).toBe("ot-sr");
  });

  it("names no pickup for a spot nobody can fill", () => {
    week(LINEUP, OFF);
    expect(text()).toContain("No one on your bench fits.");
    expect(text()).not.toMatch(PICKUP_WORDS);
    expect(coverTexts(LINEUP.holes, OFF)).toEqual([""]);
  });

  it("lists no pickup before the lineup is in, and does not call that nothing to do", () => {
    const at = (advice: WaiverAdvice) => workOut(null, { kind: "ok", advice });
    expect(at(OFF).adds).toBe(false);
    expect(at(ADVICE).adds).toBe(false);
    expect(nothingToDo(null, OFF, 0)).toBe(false);
  });

  it("gives injured reserve its own reason", () => {
    const back = { player: HURT, drop: null, toIr: null, noRoom: false };
    const notes = (advice: WaiverAdvice): string | null | undefined =>
      workOut(null, { kind: "ok", advice: { ...advice, irReturns: [back] } }).ir[0]?.notes[0];
    expect(notes(OFF)).toBe("He may not stay in IR");
    expect(notes(ADVICE)).toBe("You can't add anyone until this is done");
  });
});

describe("Trades", () => {
  const league = { week: 14, deadlineWeek: null, deadlineAt: null } as unknown as TradeLeagueOut;

  it("says trades are off in place of the deadline", () => {
    expect(deadlineNotice({ ...league, tradesOff: true }, 0)).toBe(
      "Your league has trades switched off.",
    );
    expect(deadlineNotice(league, 0)).toBeNull();
    expect(deadlineNotice({ ...league, deadlineWeek: 13 }, 0)).toBe(
      "Your league's trade deadline has passed.",
    );
  });
});
