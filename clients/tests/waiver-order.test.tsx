import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { WaiverAdvice, WaiverMove, WaiverPlayer } from "../src/core/api.gen";
import { AdviceView } from "../src/league/LeagueApp";
import { orderText } from "../src/league/order";

afterEach(cleanup);

function player(playerId: string, name: string, position: string): WaiverPlayer {
  return {
    playerId,
    name,
    position,
    team: "KC",
    injury: null,
    perGame: 10,
    updatedAt: null,
    statusChanged: false,
    averaged: false,
    counted: null,
    projected: 10,
  };
}

const STROUD = player("s", "C.J. Stroud", "QB");
const RAYMOND = player("r", "Kalif Raymond", "WR");
const DARNOLD = player("d", "Sam Darnold", "QB");
const GAY = player("g", "Matt Gay", "K");

function move(add: WaiverPlayer, drop: WaiverPlayer, extra: Partial<WaiverMove> = {}): WaiverMove {
  return {
    add,
    drop,
    gain: 6.3,
    bid: null,
    overLimit: null,
    toIr: null,
    weeksLeft: null,
    fromNextWeek: false,
    addable: null,
    after: [],
    dropStarts: false,
    ...extra,
  };
}

const FIRST = move(STROUD, RAYMOND);
const SECOND = move(GAY, DARNOLD, { gain: 4.7, after: [STROUD], dropStarts: true });

const ADVICE: WaiverAdvice = {
  played: [],
  week: 16,
  season: 2026,
  budgetLeft: null,
  projectionsAt: null,
  starters: [],
  roster: [],
  moves: [FIRST, SECOND],
  streams: [],
  linesAt: null,
  injuriesAt: null,
  trendingAt: null,
  newsWindow: null,
  refreshSeconds: null,
  resting: [],
  trending: [],
  alerts: [],
  hasDefenders: false,
  weeklySource: "sleeper",
  smallMoves: false,
  wednesdayForecast: false,
  lockHold: "",
  keepsPlayers: false,
  irReturns: [],
  lookAgain: null,
  guillotine: null,
};

describe("a pickup that only makes sense after another", () => {
  it("says so under the second move and not the first", () => {
    render(<AdviceView advice={ADVICE} now={0} onRefresh={() => {}} />);
    const line = "Only after you get C.J. Stroud: until then you need Sam Darnold.";
    expect(screen.getAllByText(line)).toHaveLength(1);
    expect(screen.queryAllByText(/Only after/)).toHaveLength(1);
  });

  it("leaves out the starter when the one dropped does not start", () => {
    expect(orderText({ ...SECOND, dropStarts: false })).toBe("Only after you get C.J. Stroud.");
  });

  it("names two earlier moves together", () => {
    expect(orderText({ ...SECOND, dropStarts: false, after: [STROUD, RAYMOND] })).toBe(
      "Only after you get C.J. Stroud and Kalif Raymond.",
    );
  });

  it("shows nothing for a move that stands alone", () => {
    expect(orderText(FIRST)).toBe("");
  });

  it("shows an answer from an older server, without the fields, as before", () => {
    const { after: _a, dropStarts: _d, ...old } = SECOND;
    expect(orderText(old as unknown as WaiverMove)).toBe("");
    render(
      <AdviceView
        advice={{ ...ADVICE, moves: [old as unknown as WaiverMove] }}
        now={0}
        onRefresh={() => {}}
      />,
    );
    expect(screen.queryByText(/Only after/)).toBeNull();
  });
});
