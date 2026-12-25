import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupOut, WaiverAdvice } from "../src/core/api.gen";
import { MatchupCard } from "../src/league/MatchupCard";
import { playoffWords } from "../src/league/playoff-week";
import { pickupJobs } from "../src/league/this-week";

const lineup = (
  round: string,
  state: "in" | "bye" | "out",
  opponent: string | null = "Them",
): LineupOut =>
  ({
    week: 16,
    team: "Little Lambs",
    opponent,
    best: [],
    startersKnown: false,
    oddsSet: null,
    oddsBest: null,
    pointsSet: null,
    opponentPoints: null,
    playoffs: { round, state, lastWeek: round === "final" },
  }) as unknown as LineupOut;

const show = (value: LineupOut) => render(<MatchupCard lineup={value} changes={0} />);

afterEach(cleanup);

const decided = (round: string, mine: number, theirs: number): LineupOut =>
  ({
    ...lineup(round, "in"),
    noOdds: null,
    oddsIfTheyFix: null,
    holes: [],
    live: { known: true, points: mine, opponentPoints: theirs, left: 0, opponentLeft: 0 },
  }) as unknown as LineupOut;

describe("a playoff game once it is decided", () => {
  const read = (value: LineupOut) => {
    const { container } = show(value);
    const card = container.querySelector(".otl-match");
    return {
      title: card?.hasAttribute("data-title"),
      words: container.querySelector(".otl-odds-line")?.textContent,
      lead: container.querySelector(".otl-odds-line strong")?.textContent,
    };
  };

  it("says the title first, on a card of its own", () => {
    expect(read(decided("final", 111.4, 104.8))).toEqual({
      title: true,
      words: "You won the title. Won by 6.6.",
      lead: "You won the title.",
    });
  });

  it("calls a lost final second place", () => {
    expect(read(decided("final", 98.1, 104.8))).toMatchObject({
      title: false,
      words: "You finished second. Lost by 6.7.",
    });
  });

  it("says where another win leads, and no more after a loss or a tie", () => {
    expect(read(decided("semifinals", 90, 80)).words).toBe(
      "You won by 10.0. You're through to the final.",
    );
    cleanup();
    expect(read(decided("semifinals", 80, 90)).words).toBe("You lost by 10.0.");
    cleanup();
    expect(read(decided("final", 90, 90))).toMatchObject({ title: false, words: "You tied." });
  });

  it("never makes a title of a consolation game", () => {
    const out = {
      ...decided("final", 90, 80),
      playoffs: { round: "final", state: "out", lastWeek: true },
    } as LineupOut;
    expect(read(out)).toMatchObject({ title: false, words: "You won by 10.0." });
  });
});

describe("what a playoff week is (#1317)", () => {
  it("names the round over the score", () => {
    show(lineup("semifinals", "in"));
    expect(screen.getByText("Week 16 · Semifinal", { exact: false })).toBeTruthy();
  });

  it("calls the last round the title game", () => {
    show(lineup("final", "in"));
    expect(screen.getByText("Week 16 · Title game", { exact: false })).toBeTruthy();
  });

  it("says a bye does not count, and where it leads", () => {
    show(lineup("quarterfinals", "bye", null));
    expect(
      screen.getByText("You're through to the semifinals. This week doesn't count for you."),
    ).toBeTruthy();
    expect(playoffWords(lineup("semifinals", "bye", null))?.note).toMatch(/to the final\./);
  });

  it("calls a game after losing a consolation game, and says a team without one is out", () => {
    show(lineup("semifinals", "out"));
    expect(screen.getByText("Week 16 · Consolation game", { exact: false })).toBeTruthy();
    expect(screen.queryByText(/Semifinal/)).toBeNull();
    const idle = playoffWords(lineup("final", "out", null));
    expect(idle).toEqual({ title: null, note: "Your title run is over." });
  });

  it("says nothing outside the playoffs", () => {
    const { playoffs: _unused, ...regular } = lineup("final", "in");
    expect(playoffWords(regular as LineupOut)).toBeNull();
  });

  it("counts pickups for this week only in the last week", () => {
    const move = {
      add: { playerId: "1", name: "Ann", position: "WR", team: "X" },
      drop: null,
      toIr: null,
      bid: null,
      gain: 2.4,
      weeksLeft: null,
      fromNextWeek: false,
      addable: "now",
    };
    const advice = {
      moves: [move],
      alerts: [],
      streams: [],
      lastWeek: true,
    } as unknown as WaiverAdvice;
    expect(pickupJobs(advice, null).pickups[0]?.span).toBe("this week");
  });
});
