/** The standings' words. Facts only: no seed, nothing clinched, nobody said to rest. */
import type { ClubStandingOut, StandingRecordOut } from "../core/api.gen";

const NAMES: Readonly<Record<string, string>> = {
  ARI: "Cardinals",
  ATL: "Falcons",
  BAL: "Ravens",
  BUF: "Bills",
  CAR: "Panthers",
  CHI: "Bears",
  CIN: "Bengals",
  CLE: "Browns",
  DAL: "Cowboys",
  DEN: "Broncos",
  DET: "Lions",
  GB: "Packers",
  HOU: "Texans",
  IND: "Colts",
  JAX: "Jaguars",
  KC: "Chiefs",
  LAC: "Chargers",
  LAR: "Rams",
  LV: "Raiders",
  MIA: "Dolphins",
  MIN: "Vikings",
  NE: "Patriots",
  NO: "Saints",
  NYG: "Giants",
  NYJ: "Jets",
  PHI: "Eagles",
  PIT: "Steelers",
  SEA: "Seahawks",
  SF: "49ers",
  TB: "Buccaneers",
  TEN: "Titans",
  WAS: "Commanders",
};

export const clubName = (code: string): string => NAMES[code] ?? code;

/** "10-4", or "7-9-1" with a tie. */
export function recordWords(record: StandingRecordOut): string {
  const { wins, losses, ties } = record;
  return ties > 0 ? `${wins}-${losses}-${ties}` : `${wins}-${losses}`;
}

/** ".750" or "1.000", as standings write it. */
export function percentWords(percent: number): string {
  return percent.toFixed(3).replace(/^0/, "");
}

const RESULTS = { W: "Won", L: "Lost", T: "Tied" } as const;

/** "W3" as "Won 3". */
export function runWords(run: string | null): string {
  if (run === null) return "";
  return `${RESULTS[run[0] as keyof typeof RESULTS]} ${run.slice(1)}`;
}

/** The line under a club's name: the game being played, or the next one. */
export function nextWords(club: ClubStandingOut): string {
  if (club.playing) return "Playing now";
  const { next } = club;
  if (next === null) return "";
  return `Week ${next.week}: ${next.home ? "vs" : "at"} ${clubName(next.opponent)}`;
}
