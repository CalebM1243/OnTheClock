/** The words of your own headline for each page under More (see more-facts.ts). Each is
 * `null` when your team isn't known or the page has nothing to say about it. */
import type {
  PlayoffOdds,
  PowerRankings,
  RivalriesOut,
  SeasonDraftReport,
  TransactionCard,
} from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { ONE_SEASON, type Lines } from "./more-facts";
import { record } from "./Luck";
import { standingsOrder } from "./Standings";
import { chanceWords, curveOf } from "./oddsChart";
import { overall, recordText, versus } from "./rivalry";

const capital = (words: string): string => words.charAt(0).toUpperCase() + words.slice(1);

/** "80% to make it, up from 72%"; once the bracket is set, the chance of the title. */
export function oddsLine(odds: PlayoffOdds): string | null {
  const { mine, bracket } = odds;
  if (mine === null) return null;
  // An older answer has no bracket at all.
  if (bracket) {
    const own = bracket.teams.find((t) => t.team === mine);
    if (own === undefined) return null;
    if (own.state === "champion") return "You won the title";
    if (own.state === "in") return `${capital(chanceWords(own.title, false))} to win the title`;
    return own.outRound === null ? "You missed the playoffs" : "You're out of the playoffs";
  }
  const team = odds.teams.find((t) => t.team === mine);
  const curve = team === undefined ? [] : curveOf(team, "playoffs");
  const [now, before] = [curve.at(-1), curve.at(-2)];
  if (now === undefined) return null;
  const words = chanceWords(now, !odds.inSeason);
  if (words === "Made it") return "You made the playoffs";
  if (words === "Missed") return "You missed the playoffs";
  const was = before === undefined ? words : chanceWords(before, false);
  const change = was === words ? "" : `, ${now > (before ?? now) ? "up" : "down"} from ${was}`;
  return `${capital(words)} to make it${change}`;
}

/** "You're 2nd, up 1". */
export function powerLine(power: PowerRankings): string | null {
  const own = power.teams.find((t) => t.team === power.myTeam);
  if (own === undefined) return null;
  const { movement } = own;
  const moved =
    own.previousRank === null || movement === 0
      ? ""
      : `, ${movement > 0 ? "up" : "down"} ${Math.abs(movement)}`;
  return `You're ${ordinal(own.rank)}${moved}`;
}

/** Luck and Lineup regret, which are read in one answer. */
export function cardLines(card: TransactionCard): Lines {
  const { mine } = card;
  const luck = card.luck?.teams.find((t) => t.team === mine)?.luck;
  const regret = card.regret?.teams.find((t) => t.team === mine)?.regret;
  return {
    standings: standingsLine(card),
    luck: luck === undefined ? null : luckLine(luck),
    regret:
      regret === undefined || regret < 0.05 ? null : `${regret.toFixed(1)} pts left on the bench`,
  };
}

/** "You're 2nd, 3-0". */
function standingsLine(card: TransactionCard): string | null {
  const teams = standingsOrder(card.luck?.teams ?? []);
  const place = teams.findIndex((team) => team.team === card.mine);
  const own = teams[place];
  if (own === undefined) return null;
  return `You're ${ordinal(place + 1)}, ${record(own.wins, own.losses, own.ties)}`;
}

function luckLine(luck: number): string {
  const wins = Math.abs(luck).toFixed(1);
  if (wins === "0.0") return "Your record fits your scores";
  return `${wins} ${wins === "1.0" ? "win" : "wins"} ${luck > 0 ? "better" : "worse"} than your scores`;
}

export const seasonsLine = (seasons: number): string | null => (seasons < 2 ? ONE_SEASON : null);

/** "Your draft: B". */
export function draftLine(report: SeasonDraftReport): string | null {
  const grade = report.teamDrafts.find((t) => t.team === report.myTeam)?.grade ?? "";
  return grade === "" ? null : `Your draft: ${grade}`;
}

/** No team has this number. */
const NOBODY = -1;

/** "26-18 against your leaguemates", over every season read. */
export function rivalLine(data: RivalriesOut): string | null {
  const rows = versus(data.pairs, data.myTeam ?? NOBODY);
  return rows.length === 0 ? null : `${recordText(overall(rows))} against your leaguemates`;
}
