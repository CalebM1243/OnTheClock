/**
 * "See your league": a made-up league for someone with no Sleeper league (an ESPN player, or
 * nobody's yet). Twelve invented teams, nine finished weeks and a tenth being played, always
 * the same, so the card shows what a real one looks like. It is labelled as a sample.
 */
import type { PeekEntry, PeekLeagueData, PeekState, PeekUser } from "./peek-read";

const TEAMS = [
  "Sunday Scaries",
  "Gridiron Gurus",
  "Bench Mob",
  "Hail Marys",
  "Fourth and Long",
  "Lucky Bounce",
  "End Zone Dance",
  "Two-Minute Drill",
  "Red Zone Regulars",
  "Blitz Happens",
  "Monday Miracles",
  "Flex Appeal",
];
const WEEKS_DONE = 9;
/** Chosen so the sample has something to say: a high-scoring team with a hard schedule. */
const SEED = 61;
export const SAMPLE_USER: PeekUser = { userId: "100000000000000001", name: "Sunday Scaries" };
export const SAMPLE_STATE: PeekState = { season: "2026", previousSeason: "2025", week: 10 };

const sampleId = (at: number): string => `1000000000000000${String(at + 1).padStart(2, "0")}`;

/** The same numbers every time: a small generator, not chance. */
function numbers(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 1103515245 + 12345) % 2147483648;
    return state / 2147483648;
  };
}

interface Tally {
  wins: number;
  losses: number;
  points: number;
  possible: number;
}

/** The six pairs of one week. Round robin: team 0 stays, the rest turn, so each week has a
 * different opponent. */
function pairsOf(week: number): readonly (readonly [number, number])[] {
  const turn = [0, ...Array.from({ length: 11 }, (_, at) => 1 + ((at + week) % 11))];
  return Array.from({ length: 6 }, (_, pair) => [turn[pair] ?? 0, turn[11 - pair] ?? 0] as const);
}

/** One game's result into the standings. */
function count(row: Tally | undefined, own: number, other: number, extra: number): void {
  if (row === undefined) return;
  if (own > other) row.wins += 1;
  else row.losses += 1;
  row.points += own;
  row.possible += own + extra;
}

/** One week's scores; a week still being played is partly scored and counts for nothing yet. */
function sampleWeek(week: number, next: () => number, tally: Tally[]): PeekEntry[] {
  const live = week > WEEKS_DONE;
  const entries: PeekEntry[] = [];
  pairsOf(week).forEach(([a, b], pair) => {
    const scores = [a, b].map((seat) => {
      const score = Math.round((122 - seat * 2.2 + (next() - 0.5) * 56) * 10) / 10;
      return live ? Math.round(score * 4.5) / 10 : score;
    });
    [a, b].forEach((seat, at) => {
      entries[seat] = {
        rosterId: seat + 1,
        matchupId: pair + 1,
        points: scores[at] ?? 0,
        starters: [],
        starterPoints: [],
      };
      if (!live) count(tally[seat], scores[at] ?? 0, scores[1 - at] ?? 0, 6 + next() * 14);
    });
  });
  return entries;
}

export function sampleLeague(seed = SEED): PeekLeagueData {
  const next = numbers(seed);
  const tally: Tally[] = TEAMS.map(() => ({ wins: 0, losses: 0, points: 0, possible: 0 }));
  const weeks = new Map<number, PeekEntry[]>();
  for (let week = 1; week <= WEEKS_DONE + 1; week += 1)
    weeks.set(week, sampleWeek(week, next, tally));
  return {
    league: {
      leagueId: "100000000000000002",
      name: "Sample League",
      season: SAMPLE_STATE.season,
      status: "in_season",
      teams: TEAMS.length,
      draftId: null,
      playoffStart: 15,
      lastScored: WEEKS_DONE,
      bestBall: false,
      chopped: false,
      winnerRoster: null,
      spots: [],
    },
    rosters: tally.map((row, at) => ({
      rosterId: at + 1,
      ownerId: sampleId(at),
      coOwners: [],
      wins: row.wins,
      losses: row.losses,
      ties: 0,
      points: Math.round(row.points * 100) / 100,
      possible: Math.round(row.possible * 100) / 100,
      out: null,
    })),
    managers: TEAMS.map((name, at) => ({
      userId: sampleId(at),
      name,
      teamName: name,
      avatar: null,
    })),
    weeks,
    draft: null,
  };
}
