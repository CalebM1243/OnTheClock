/** How the chance has moved since today's first look (issue #1506). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupOut } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { CHANCE_KEY, ChanceContext, movedSince, type Whose } from "../src/league/chance-seen";
import { MatchupCard } from "../src/league/MatchupCard";
import { gapLine, leftLine, oddsSentence } from "../src/league/matchup-words";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function store(): TextStore {
  const kept = new Map<string, string>();
  return {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
  };
}

const blocked: TextStore = {
  getItem: () => {
    throw new Error("blocked");
  },
  setItem: () => {
    throw new Error("blocked");
  },
};

const whose = (more: Partial<Whose> = {}): Whose => ({
  storage: store(),
  platform: "sleeper",
  leagueId: "1",
  username: "me",
  ...more,
});

const NOON = new Date(2026, 11, 27, 12, 0).getTime();
const HOUR = 3_600_000;

function lineup(chance: number, more: Partial<LineupOut> = {}): LineupOut {
  const kickoff = new Date(NOON + 3 * HOUR).toISOString();
  const player = { playerId: "a", name: "A", low: 1, high: 9, projected: 5, kickoff };
  return {
    week: 16,
    team: "Mine",
    opponent: "Theirs",
    noOdds: null,
    startersKnown: true,
    oddsSet: chance,
    oddsBest: chance,
    oddsIfTheyFix: null,
    pointsSet: 100,
    opponentPoints: 90,
    best: [{ slot: "RB", player }],
    ...more,
  } as unknown as LineupOut;
}

const look = (of: Whose, chance: number, at: number, more = {}) =>
  movedSince(of, lineup(chance, more), chance, at);

/** A kickoff some hours after the usual one. */
const kicksOff = (hours: number): Partial<LineupOut> => {
  const seat = lineup(0.5).best[0]!;
  const kickoff = new Date(NOON + (3 + hours) * HOUR).toISOString();
  return { best: [{ ...seat, player: { ...seat.player!, kickoff } }] };
};

describe("the move since today's first look", () => {
  it("says up or down, with the time of the first look", () => {
    const mine = whose();
    expect(look(mine, 0.58, NOON)).toBeNull();
    expect(look(mine, 0.8, NOON + HOUR)).toMatchObject({ from: 0.58, up: true, at: "noon" });
    expect(look(mine, 0.4, NOON + 2 * HOUR)).toMatchObject({ from: 0.58, up: false });
  });

  it("says nothing under 3 points", () => {
    const mine = whose();
    look(mine, 0.58, NOON);
    expect(look(mine, 0.604, NOON + HOUR)).toBeNull();
    expect(look(mine, 0.61, NOON + HOUR)).not.toBeNull();
  });

  it("starts again on another day, week or league", () => {
    const mine = whose();
    look(mine, 0.58, NOON);
    expect(look(mine, 0.8, NOON + 24 * HOUR - 1000)).toBeNull();
    look(mine, 0.58, NOON);
    expect(look(mine, 0.8, NOON + HOUR, { week: 17 })).toBeNull();
    look(mine, 0.58, NOON);
    expect(look({ ...mine, leagueId: "2" }, 0.8, NOON + HOUR)).toBeNull();
  });

  it("reads damaged or older text as no look", () => {
    const mine = whose();
    for (const text of ["", "{", "null", "[1]", '{"sleeper|1|me|Mine":{"chance":0.2}}']) {
      mine.storage.setItem(CHANCE_KEY, text);
      expect(look(mine, 0.58, NOON)).toBeNull();
      expect(look(mine, 0.8, NOON + HOUR)).not.toBeNull();
    }
  });

  it("keeps leagues apart and drops yesterday's", () => {
    const mine = whose();
    look(mine, 0.58, NOON);
    look({ ...mine, leagueId: "2" }, 0.3, NOON);
    expect(look(mine, 0.8, NOON + HOUR)).not.toBeNull();
    look({ ...mine, leagueId: "3" }, 0.3, NOON + 24 * HOUR, kicksOff(24));
    expect(Object.keys(JSON.parse(mine.storage.getItem(CHANCE_KEY) ?? ""))).toHaveLength(1);
  });

  it("keeps no first look on a day without a game", () => {
    const friday = whose();
    look(friday, 0.58, NOON - 48 * HOUR);
    expect(look(friday, 0.8, NOON - 47 * HOUR)).toBeNull();
  });

  const scored = (points: Record<string, number>, theirs: number | null) => ({
    best: Object.entries(points).map(([name, value]) => ({
      slot: "RB",
      player: {
        playerId: name,
        name,
        scored: value,
        kickoff: new Date(NOON - HOUR).toISOString(),
      },
    })),
    live: { opponentPoints: theirs },
  });

  it("names your best scorer since then when it went up, and their team when down", () => {
    const mine = whose();
    look(mine, 0.4, NOON, scored({ Ann: 10, Bo: 5 }, 30));
    const up = look(mine, 0.6, NOON + HOUR, scored({ Ann: 12, Bo: 13.4 }, 31));
    expect(up?.who?.name).toBe("Bo");
    expect(up?.who?.by).toBeCloseTo(8.4);
    const down = look(mine, 0.2, NOON + HOUR, scored({ Ann: 12, Bo: 13.4 }, 44));
    expect(down?.who).toEqual({ name: "Theirs", by: 14 });
  });

  it("names nobody who wasn't there then, or for less than a point", () => {
    const mine = whose();
    look(mine, 0.4, NOON, scored({ Ann: 10 }, 30));
    const later = look(mine, 0.6, NOON + HOUR, scored({ Ann: 10.5, Cy: 20 }, 30));
    expect(later?.up).toBe(true);
    expect(later?.who).toBeNull();
  });

  it("does not count their points as new when they were unknown at the first look", () => {
    const mine = whose();
    look(mine, 0.6, NOON, scored({ Ann: 10 }, null));
    expect(look(mine, 0.2, NOON + HOUR, scored({ Ann: 10 }, 44))?.who).toBeNull();
  });

  it("is quiet with storage blocked or without it", () => {
    const mine = whose({ storage: blocked });
    look(mine, 0.58, NOON);
    expect(look(mine, 0.8, NOON + HOUR)).toBeNull();
    expect(movedSince(null, lineup(0.8), 0.8, NOON)).toBeNull();
  });
});

describe("on the matchup card", () => {
  const card = (of: Whose, shown: LineupOut, changes = 0) =>
    render(
      <ChanceContext.Provider value={of}>
        <MatchupCard lineup={shown} changes={changes} />
      </ChanceContext.Provider>,
    );

  function seenAtNoon(): Whose {
    vi.useFakeTimers({ now: NOON, toFake: ["Date"] });
    const mine = whose();
    card(mine, lineup(0.58));
    cleanup();
    vi.setSystemTime(NOON + HOUR);
    return mine;
  }

  it("shows the move and reads it out as one sentence", () => {
    const { container } = card(seenAtNoon(), lineup(0.8));
    expect(screen.getByText("up from 58% at noon").getAttribute("aria-hidden")).toBe("true");
    expect(container.querySelector(".otl-odds-said")?.textContent).toBe(
      "80% to win this week, up from 58% at noon.",
    );
    expect(container.querySelector(".otl-chance-moved")).not.toBeNull();
  });

  it("gives way to the green part with changes", () => {
    const { container } = card(seenAtNoon(), lineup(0.8, { oddsBest: 0.86 }), 1);
    expect(container.querySelector(".otl-moved, .otl-chance-moved")).toBeNull();
  });

  it("says nothing of an older read", () => {
    const live = { known: true, unscored: true, points: 1, left: 1, opponentLeft: 1 };
    const { container } = card(seenAtNoon(), lineup(0.8, { live } as Partial<LineupOut>));
    expect(container.querySelector(".otl-moved, .otl-chance-moved")).toBeNull();
  });
});

describe("who is left, beside the move", () => {
  it("is said short, so both fit one line", () => {
    const live = { known: true, points: 1, opponentPoints: 2, left: 7, opponentLeft: 6 };
    const games = { live } as unknown as LineupOut;
    expect(leftLine({ ...lineup(0.8), ...games })).toBe("7 of yours and 6 of theirs left.");
    expect(leftLine({ ...lineup(0.8), ...games }, true)).toBe("7 of yours, 6 of theirs left");
  });
});

describe("a second chance that says something", () => {
  const made = (set: number, best: number, more: Partial<LineupOut> = {}) =>
    lineup(set, { oddsBest: best, ...more });

  it.each([
    [0.001, 0.004],
    [0.12, 0.124],
  ])("is left out when its words are the same (%f, %f)", (set, best) => {
    expect(oddsSentence(made(set, best), 1)).toMatch(/to win this week\.$/);
  });

  it("says before any pickup when a spot waits for one", () => {
    expect(oddsSentence(made(0.15, 0.18), 2, true)).toBe(
      "15% to win this week. 18% once you make the 2 lineup changes, before any pickup.",
    );
    expect(oddsSentence(made(0.15, 0.18), 2)).toBe(
      "15% to win this week. 18% once you make the 2 lineup changes.",
    );
  });

  it("is judged the same way in a guillotine league", () => {
    const survive = (chanceSet: number, chanceBest: number, chanceIfTheyFix: number | null) =>
      lineup(0.5, {
        survive: { teamsLeft: 8, chanceSet, chanceBest, chanceIfTheyFix, teams: [] },
      } as unknown as Partial<LineupOut>);
    expect(oddsSentence(survive(0.93, 0.932, null), 1)).toBe("93% to survive this week.");
    expect(oddsSentence(survive(0.93, 0.97, null), 1, true)).toContain("before any pickup.");
    expect(gapLine(survive(0.93, 0.93, 0.933), 0)).toBe("");
    expect(gapLine(survive(0.93, 0.93, 0.9), 0)).toBe("90% if rivals fill their gaps.");
  });

  it("drops their gap when filling it changes nothing shown", () => {
    expect(gapLine(made(0.4, 0.4, { oddsIfTheyFix: 0.404 }), 0)).toBe("");
    expect(gapLine(made(0.4, 0.4, { oddsIfTheyFix: 0.31 }), 0)).toBe("31% if they fill their gap.");
    expect(gapLine(made(0.4, 0.4), 0)).toBe("");
  });

  it("sets their gap beside the chance with your own changes made (issue #1625)", () => {
    // Read under "50% to win", a bare "68% if they fill their gap" said their repair helps you.
    expect(gapLine(made(0.5, 0.684, { oddsIfTheyFix: 0.682 }), 3)).toBe("");
    expect(gapLine(made(0.5, 0.68, { oddsIfTheyFix: 0.61 }), 3)).toBe(
      "61% if both lineups are fixed.",
    );
    // The same as the chance now, and still 18 under the one with the changes.
    expect(gapLine(made(0.5, 0.68, { oddsIfTheyFix: 0.5 }), 1)).toBe(
      "50% if both lineups are fixed.",
    );
    const survive = { teamsLeft: 8, chanceSet: 0.9, chanceBest: 0.94, teams: [] };
    const field = (chanceIfTheyFix: number) =>
      lineup(0.5, { survive: { ...survive, chanceIfTheyFix } } as unknown as Partial<LineupOut>);
    expect(gapLine(field(0.91), 2)).toBe("91% if every lineup is fixed.");
    expect(gapLine(field(0.941), 2)).toBe("");
    expect(gapLine(field(0.004), 2)).toBe("Under 1% if every lineup is fixed.");
  });

  it("draws no green without its sentence", () => {
    const { container } = render(<MatchupCard lineup={made(0.12, 0.124)} changes={1} />);
    expect(container.querySelector(".otl-chance-gain")).toBeNull();
    cleanup();
    const shown = render(<MatchupCard lineup={made(0.12, 0.2)} changes={1} />);
    expect(shown.container.querySelector(".otl-chance-gain")).not.toBeNull();
  });
});
