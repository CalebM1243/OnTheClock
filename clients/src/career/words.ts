/** What the career page says in words (#2224). */
import type { CareerLeague, CareerTotals, SeasonRecord } from "../core/api.gen";
import { ordinal } from "../core/ordinal";

export const NO_NAME =
  "Choose one of your Sleeper leagues on the League page, and your career shows here.";
export const ADD_SLEEPER = "Play on Sleeper too? Choose one of your leagues on the League page.";
export const NOTE = "On Sleeper, a team you took over part way counts its whole record.";

const many = (n: number, one: string): string => `${n} ${one}${n === 1 ? "" : "s"}`;

export function winShare(of: { wins: number; losses: number; ties: number }): number {
  const games = of.wins + of.losses + of.ties;
  return games === 0 ? 0 : (of.wins + of.ties / 2) / games;
}

export const percent = (share: number): string => `${Math.round(share * 100)}%`;

export function record(of: { wins: number; losses: number; ties: number }): string {
  return of.ties > 0 ? `${of.wins}-${of.losses}-${of.ties}` : `${of.wins}-${of.losses}`;
}

/** "7 seasons, 19 leagues, 131 wins and 98 losses, 3 titles". */
export function headline(totals: CareerTotals): string {
  return [
    many(totals.seasons.length, "season"),
    many(totals.leagues, "league"),
    `${many(totals.wins, "win")} and ${many(totals.losses, "loss").replace("losss", "losses")}`,
    ...(totals.ties > 0 ? [many(totals.ties, "tie")] : []),
    many(totals.titles, "title"),
  ].join(", ");
}

export function seasonLine(season: SeasonRecord): string {
  return `${record(season)}, ${percent(winShare(season))} won`;
}

/** What a league's row says after its name. */
export function leagueLine(league: CareerLeague): string {
  switch (league.kind) {
    case "playing":
      return "In progress";
    case "left_out":
      return "Not counted";
    case "apart":
      return league.title ? "Counted apart. Champion." : "Counted apart";
    case "counted": {
      const place = `${ordinal(league.place)} of ${league.teams}`;
      const end = league.title ? "champion" : league.playoffs ? "playoffs" : "";
      return [record(league), place, end].filter(Boolean).join(", ");
    }
  }
}

export function notCounted(totals: CareerTotals, older = 0): string | null {
  const said = [
    ...(older > 0
      ? [`Only your newest leagues are read: ${many(older, "older one")} left out.`]
      : []),
    ...(totals.apart > 0
      ? [
          `${many(totals.apart, "best ball, guillotine or one-week league")} counted apart (titles still count).`,
        ]
      : []),
    ...(totals.leftOut > 0 ? [`${many(totals.leftOut, "league")} left out: never finished.`] : []),
  ];
  return said.length === 0 ? null : said.join(" ");
}

export const FIRST_SEASON = "Your first season is still on. Your record goes here once it ends.";
export const NOT_COUNTED_HERE = "These leagues aren't counted here.";

/** For someone with no league counted yet: what to say instead of a card of zeros (#2672). */
export function nothingYet(
  leagues: readonly CareerLeague[],
  totals: CareerTotals,
  older = 0,
): string {
  if (leagues.every((l) => l.kind === "playing")) return FIRST_SEASON;
  // Something older was played too, so it isn't a first season.
  if (leagues.some((l) => l.kind === "playing")) {
    return "Your record goes here once this season ends.";
  }
  return [NOT_COUNTED_HERE, notCounted(totals, older)].filter(Boolean).join(" ");
}

/** True where a league here has a title to show, counted apart ones included. */
export const hasTitle = (leagues: readonly CareerLeague[]): boolean =>
  leagues.some((l) => l.title && (l.kind === "counted" || l.kind === "apart"));
