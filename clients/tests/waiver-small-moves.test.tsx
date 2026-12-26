/** The Waivers tab with the lower floor and the Wednesday forecast (issue #724). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { WaiverAdvice, WaiverMove, WaiverPlayer } from "../src/core/api.gen";
import { AdviceView } from "../src/league/Waivers";

afterEach(cleanup);

function move(id: string, name: string, gain: number): WaiverMove {
  const add: WaiverPlayer = {
    playerId: id,
    name,
    position: "RB",
    team: "KC",
    injury: null,
    perGame: 7,
    projected: 7,
    updatedAt: null,
    statusChanged: false,
    averaged: false,
    counted: null,
  };
  return {
    add,
    drop: null,
    gain,
    bid: null,
    overLimit: null,
    toIr: null,
    weeksLeft: null,
    fromNextWeek: false,
    after: [],
    dropStarts: false,
    addable: null,
  };
}

function view(extra: Partial<WaiverAdvice>): void {
  const advice: WaiverAdvice = {
    week: 5,
    season: 2026,
    played: [],
    guillotine: null,
    starters: [],
    roster: [],
    moves: [move("1", "Big Gain", 9), move("2", "Little Gain", 2.4)],
    budgetLeft: null,
    projectionsAt: null,
    resting: [],
    lookAgain: null,
    trending: [],
    trendingAt: null,
    newsWindow: null,
    refreshSeconds: null,
    alerts: [],
    irReturns: [],
    weeklySource: "sleeper",
    streams: [],
    linesAt: null,
    injuriesAt: null,
    hasDefenders: false,
    smallMoves: false,
    wednesdayForecast: false,
    lockHold: "",
    keepsPlayers: false,
    ...extra,
  };
  render(<AdviceView advice={advice} now={0} onRefresh={() => undefined} />);
}

const forecast = /come from our\s+Wednesday forecast/;
const unproven = /not been shown to beat the most active managers/;

describe("smaller waiver moves", () => {
  it("shows the first claim large, but never a small gain", () => {
    view({ smallMoves: true });
    const large = document.querySelectorAll(".otl-row[data-lead]");
    expect(large).toHaveLength(1);
    expect(large[0]?.textContent).toContain("Big Gain");
    cleanup();
    view({ smallMoves: true, moves: [move("2", "Little Gain", 2.4)] });
    expect(document.querySelector(".otl-row[data-lead]")).toBeNull();
    expect(screen.getByText("Add Little Gain")).toBeTruthy();
  });

  it("says the forecast is used, marks the small gain and keeps the warning", () => {
    view({ smallMoves: true, wednesdayForecast: true });
    expect(screen.getByText(forecast)).toBeTruthy();
    expect(screen.getAllByText("Small gain")).toHaveLength(1);
    expect(screen.getByText(/\+2\.4 pts/).closest("li")?.textContent).toContain("Small gain");
    expect(screen.getByText(unproven)).toBeTruthy();
  });

  it("does not mention the forecast after kickoff", () => {
    view({ smallMoves: true });
    expect(screen.queryByText(forecast)).toBeNull();
    expect(screen.getByText(unproven)).toBeTruthy();
  });

  it("changes nothing for everyone else", () => {
    view({});
    expect(screen.queryByText(forecast)).toBeNull();
    expect(screen.queryByText("Small gain")).toBeNull();
    expect(screen.getByText(/still being tested against real managers/)).toBeTruthy();
  });
});
