/** Your ESPN seasons (#2537), added up apart from Sleeper's: only games against managers
 * still in each league are saved, so no number here is a final record. */
import type { EspnCareerLeague, EspnSeason } from "../core/api.gen";
import { percent, record, winShare } from "./words";

export const ESPN_HEADING = "On ESPN, against managers still in your leagues";
export const ESPN_UNNAMED = "ESPN league";

export interface EspnTotals {
  readonly leagues: number;
  readonly seasons: number;
  readonly wins: number;
  readonly losses: number;
  readonly ties: number;
}

export function espnTotals(leagues: readonly EspnCareerLeague[]): EspnTotals {
  const all = leagues.flatMap((l) => l.seasons);
  const sum = (of: (s: EspnSeason) => number): number => all.reduce((n, s) => n + of(s), 0);
  return {
    leagues: leagues.length,
    seasons: new Set(all.map((s) => s.season)).size,
    wins: sum((s) => s.wins),
    losses: sum((s) => s.losses),
    ties: sum((s) => s.ties),
  };
}

const many = (n: number, one: string): string => `${n} ${one}${n === 1 ? "" : "s"}`;

export function espnSpan(totals: EspnTotals): string {
  return [
    `${percent(winShare(totals))} won`,
    many(totals.seasons, "season"),
    many(totals.leagues, "league"),
  ].join(", ");
}

/** A season's row after the league's name. */
export function espnLine(season: EspnSeason, leftOut: boolean): string {
  return [
    ...(season.champion === true ? ["champion"] : []),
    `${record(season)} in ${many(season.games, "game")}`,
    `${season.pointsPerGame.toFixed(1)} points a game`,
    ...(leftOut ? ["games against managers who left aren't counted"] : []),
  ].join(", ");
}

export interface EspnTitle {
  readonly key: string;
  readonly season: string;
  /** The league's name, or "ESPN league". */
  readonly league: string;
}

/** Your ESPN titles, newest first. Champions are known from 2026 on. */
export function espnTitles(leagues: readonly EspnCareerLeague[]): EspnTitle[] {
  return leagues
    .flatMap((l) =>
      l.seasons
        .filter((s) => s.champion === true)
        .map((s) => ({
          key: `espn-${l.leagueId}-${s.season}`,
          season: s.season,
          league: l.name ?? ESPN_UNNAMED,
        })),
    )
    .sort((a, b) => b.season.localeCompare(a.season));
}

export const SINCE = "ESPN champions are known since 2026.";
