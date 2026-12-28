/** What the career page says in words (#2224). */
import type { CareerLeague, CareerTotals, SeasonRecord } from "../core/api.gen";
import { ordinal } from "../core/ordinal";

export const NO_NAME =
  "Choose one of your Sleeper leagues on the League page, and your career shows here.";
/** Said to someone whose chosen league is on ESPN and who has given no Sleeper name. */
export const ESPN_ONLY =
  "Your career is made from Sleeper leagues only, so your ESPN league isn't in it. Its " +
  "past seasons are under League history, on the League page.";
export const NOTE = "Sleeper leagues only. A team you took over part way counts its whole record.";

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

export function notCounted(totals: CareerTotals): string | null {
  const said = [
    ...(totals.apart > 0
      ? [
          `${many(totals.apart, "best ball, guillotine or one-week league")} counted apart (titles still count).`,
        ]
      : []),
    ...(totals.leftOut > 0 ? [`${many(totals.leftOut, "league")} left out: never finished.`] : []),
  ];
  return said.length === 0 ? null : said.join(" ");
}
