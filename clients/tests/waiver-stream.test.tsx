/** The defense stream block of the Waivers tab. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { WaiverAdvice, WaiverPlayer, WaiverStream } from "../src/core/api.gen";
import { AdviceView } from "../src/league/Waivers";

afterEach(cleanup);

const NOW = Date.parse("2026-12-22T18:00:00Z");

function player(id: string, name: string, position: string): WaiverPlayer {
  return {
    playerId: id,
    name,
    position,
    team: "KC",
    injury: null,
    perGame: 7,
    projected: 7,
    updatedAt: null,
    statusChanged: false,
    averaged: false,
    counted: null,
  };
}

const SWAP: WaiverStream = {
  add: player("HOU", "Houston", "DEF"),
  addPoints: 11.5,
  current: player("CHI", "Chicago", "DEF"),
  currentPoints: 6.2,
  drop: player("CHI", "Chicago", "DEF"),
  needsDrop: false,
  bid: 0,
  addable: null,
};

function view(extra: Partial<WaiverAdvice>): void {
  const advice: WaiverAdvice = {
    week: 16,
    season: 2026,
    played: [],
    lookAgain: null,
    guillotine: null,
    starters: [],
    roster: [],
    moves: [],
    budgetLeft: 50,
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
    linesAt: "2026-12-22T16:00:00Z",
    injuriesAt: null,
    hasDefenders: false,
    ...extra,
  };
  render(<AdviceView advice={advice} now={NOW} onRefresh={() => undefined} />);
}

const title = /Defense to stream in week 16/;

describe("the defense stream block", () => {
  it("says when the numbers come without injury news", () => {
    view({ notes: ["Injury news isn't available right now. Check your players before kickoff."] });
    expect(screen.getByText(/^Injury news isn't available/)).toBeTruthy();
  });

  it("says whose seed is settled, when the server does", () => {
    view({ resting: ["The Bills' seed is settled: their starters may sit."] });
    expect(screen.getByText(/The Bills' seed is settled/)).toBeTruthy();
  });

  it("shows the difference, the drop and the bid, with both totals in the notes", () => {
    view({ streams: [SWAP] });
    const card = screen.getByRole("heading", { name: title }).parentElement;
    const text = card?.textContent ?? "";
    expect(text).toMatch(/Add Houston\s+DEF\s+KC/);
    expect(text).toContain("+5.3 pts");
    expect(text).toMatch(/Drop Chicago\s+DEF\s+KC/);
    expect(text).not.toContain("11.5");
    expect(text).not.toContain("6.2");
    expect(text).toContain("Bid $0");
    const fold = document.querySelector(".ots-about")?.textContent;
    expect(fold).toContain("default scoring");
    expect(fold).toContain("nflverse (CC BY 4.0), read 2 h ago");
    expect(fold).toContain("By the line: Houston 11.5 pts, Chicago 6.2 pts.");
  });

  it("names an empty spot and leaves out the bid without FAAB", () => {
    view({ streams: [{ ...SWAP, current: null, currentPoints: 0, drop: null, bid: null }] });
    const text = document.body.textContent ?? "";
    expect(text).toContain("Your DEF spot is empty");
    expect(text).not.toMatch(/bid \$/i);
    expect(text).not.toContain("drop someone");
  });

  it("gives the defense in the spot in the notes when someone else is dropped", () => {
    const other = { ...SWAP.add, playerId: "other", name: "Spare Back", position: "RB" };
    view({ streams: [{ ...SWAP, drop: other }] });
    const text = document.body.textContent ?? "";
    expect(text).toContain("Drop Spare Back");
    expect(text).toContain("Chicago 6.2 pts");
  });

  it("says someone must be dropped when the roster is full", () => {
    view({ streams: [{ ...SWAP, current: null, drop: null, needsDrop: true }] });
    expect(document.body.textContent).toContain("drop someone to make room");
  });

  it("gives the whole total as the gain of an empty spot", () => {
    view({ streams: [{ ...SWAP, current: null, currentPoints: 0, drop: null }] });
    expect(document.body.textContent).toContain("+11.5 pts");
  });

  it("says when nothing is a point better", () => {
    view({});
    expect(screen.getByText(/No defense swap to make this week/)).toBeTruthy();
  });

  it("is left out without lines, also for a server that sends none", () => {
    view({ linesAt: null });
    expect(screen.queryByRole("heading", { name: title })).toBeNull();
    cleanup();
    const old = { linesAt: undefined, streams: undefined } as unknown as Partial<WaiverAdvice>;
    view(old);
    expect(screen.queryByRole("heading", { name: title })).toBeNull();
  });
});
