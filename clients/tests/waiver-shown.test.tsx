/** One projection a player (issue #1470): the Waivers tab prints the Lineup tab's number
 * where the server sends it (`shown`), and changes nothing else. */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { WaiverAdvice, WaiverMove, WaiverPlayer } from "../src/core/api.gen";
import { asShown } from "../src/league/counted";
import { pickupMove } from "../src/league/move-row";
import { AdviceView } from "../src/league/Waivers";

afterEach(cleanup);

const NOW = Date.parse("2026-12-22T18:00:00Z");

function player(id: string, over: Partial<WaiverPlayer> = {}): WaiverPlayer {
  return {
    playerId: id,
    name: id,
    position: "RB",
    team: "KC",
    injury: null,
    perGame: 0,
    projected: 13.7,
    updatedAt: null,
    statusChanged: false,
    averaged: false,
    counted: null,
    ...over,
  };
}

const shown = (projected: number, counted: number | null = null) => ({ projected, counted });

function move(add: WaiverPlayer, drop: WaiverPlayer): WaiverMove {
  return {
    add,
    drop,
    after: [],
    dropStarts: false,
    bid: null,
    overLimit: null,
    weeksLeft: null,
    gain: 4,
    toIr: null,
    fromNextWeek: false,
    addable: null,
  };
}

function advice(roster: WaiverPlayer[], moves: WaiverMove[] = []): WaiverAdvice {
  return {
    week: 16,
    season: 2026,
    played: [],
    lookAgain: null,
    guillotine: null,
    starters: [],
    roster,
    moves,
    budgetLeft: null,
    projectionsAt: null,
    resting: [],
    trending: [],
    trendingAt: null,
    newsWindow: null,
    refreshSeconds: null,
    alerts: [],
    irReturns: [],
    weeklySource: "sleeper",
    smallMoves: false,
    wednesdayForecast: false,
    lockHold: "",
    keepsPlayers: false,
    streams: [],
    linesAt: null,
    injuriesAt: null,
    hasDefenders: false,
  };
}

function text(given: WaiverAdvice): string {
  const { container } = render(<AdviceView advice={given} now={NOW} onRefresh={() => undefined} />);
  return container.textContent ?? "";
}

const NOTE = "Moves are still worked out from Sleeper's.";

describe("this week's number on the Waivers tab", () => {
  it("is the one the server says to show, in the roster and on a move", () => {
    const add = player("Add", { projected: 9, shown: shown(16) });
    const drop = player("Drop", { projected: 8, shown: shown(12.2) });
    const page = text(advice([drop], [move(add, drop)]));
    expect(page).toContain("16.0 this week");
    expect(page).toContain("12.2");
    expect(page).not.toContain("9.0 this week");
    expect(page).not.toContain("8.0");
    expect(page).toContain(NOTE);
    expect(page).toContain("Lineup shows the same average.");
  });

  it("is today's where the server sends no other", () => {
    const page = text(advice([player("Kyren")]));
    expect(page).toContain("13.7");
    expect(page).not.toContain(NOTE);
    expect(page).not.toContain("Lineup shows the same average.");
  });

  it("keeps both numbers of a doubtful player together", () => {
    const doubtful = player("Keenan", {
      injury: "Questionable",
      projected: 11.2,
      counted: 7,
      shown: shown(12.2, 7.7),
    });
    const page = text(advice([doubtful]));
    expect(page).toContain("7.7");
    expect(page).toContain("12.2 if he plays");
    expect(page).not.toContain("11.2");
  });

  it("leaves the points off a row the shown numbers would argue against", () => {
    const add = player("Add", { projected: 10, shown: shown(8) });
    const drop = player("Drop", { projected: 9, shown: shown(11) });
    const row = pickupMove(move(add, drop), advice([drop]), NOW);
    expect([row.first.note, row.second?.note]).toEqual([null, null]);
    expect(row.points).toBe("+4.0 pts");
  });

  it("leaves a player with nothing else to show as he was", () => {
    const plain = player("Bo");
    expect(asShown(plain)).toBe(plain);
  });

  it("says that a locked player's number is from before his game", () => {
    const words = "Locked players show their projection from before kickoff, not their score.";
    const roster = [player("Kyren"), player("Bo")];
    expect(text({ ...advice(roster), played: ["Kyren"] })).toContain(words);
    cleanup();
    expect(text({ ...advice(roster), played: ["Someone else"] })).not.toContain(words);
  });
});
