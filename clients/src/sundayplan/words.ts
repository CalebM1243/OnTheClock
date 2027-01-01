/** What "Your Sunday" says. */
import type { NflGameOut } from "../core/api.gen";
import type { MyLeague } from "../league/all-leagues";
import type { Man, Side } from "./model";

export const SIDES: readonly (readonly [Side, string])[] = [
  ["for", "Cheer for"],
  ["against", "Cheer against"],
  ["both", "Both ways"],
];

const OFF = { postponed: "Postponed", canceled: "Canceled" } as const;

/** The score, `""` before there is one. */
export const scoreLine = ({ away, home, awayScore, homeScore }: NflGameOut): string =>
  awayScore === null || homeScore === null ? "" : `${away} ${awayScore}, ${home} ${homeScore}`;

/** "Final", "Q3 4:12, FOX". */
export function stateLine(game: NflGameOut): string {
  if (game.state === "postponed" || game.state === "canceled") return OFF[game.state];
  if (game.state === "over") return "Final";
  const now = game.state === "on" ? (game.time ?? "On now") : "";
  return [now, game.channel ?? ""].filter(Boolean).join(", ");
}

/** "3 starters, 41.2 expected points": the sum the order goes by. */
export function weightLine(men: readonly Man[], expected: number): string {
  const starts = men.reduce((sum, man) => sum + man.mine.length + man.theirs.length, 0);
  return `${starts} ${starts === 1 ? "start" : "starts"}, ${expected.toFixed(1)} expected points`;
}

const inLeagues = (leagues: readonly MyLeague[]): string => {
  const [first] = leagues;
  return leagues.length === 1 && first !== undefined ? first.name : `${leagues.length} leagues`;
};

/** "Yours in 2 leagues · against you in Office league". */
export function heldLine({ mine, theirs }: Man): string {
  return [
    mine.length > 0 ? `yours in ${inLeagues(mine)}` : "",
    theirs.length > 0 ? `against you in ${inLeagues(theirs)}` : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

/** The league beside a man, where there is more than one: his side is the column. */
export function badge(man: Man): string {
  if (man.side === "both") return heldLine(man);
  return inLeagues(man.side === "for" ? man.mine : man.theirs);
}

/** "J. Harlow" for half a phone's width; a defense keeps its name. */
export function shortName(name: string): string {
  const [first, ...rest] = name.split(" ");
  // A name with a number is a made-up one, and "R. 1" says nothing.
  if (first === undefined || rest.length === 0 || / (D\/ST|Defense)$/.test(name) || /\d/.test(name))
    return name;
  return `${first.charAt(0)}. ${rest.join(" ")}`;
}

/** "12.4 pts", "12.4 to 13 pts" where your leagues score apart. */
export function pointsLine(scored: Man["scored"]): string {
  if (scored === null) return "";
  const [from, to] = [scored[0].toFixed(1), scored[1].toFixed(1)];
  return from === to ? `${from} pts` : `${from} to ${to} pts`;
}

export const lineupHref = (league: MyLeague): string => {
  const path = `/app/league/#lineup/${league.platform}/${league.leagueId}`;
  return league.platform === "sleeper" ? `${path}/${league.username ?? ""}` : path;
};

/** With one league its name is said here and nowhere else on the page. */
export function countedLine(leagues: readonly MyLeague[], read: number, left: number): string {
  const [only] = leagues;
  if (leagues.length === 1 && only !== undefined) {
    if (left > 0) return "Reading your league…";
    return read === 1 ? `Your starters and your opponent's in ${only.name}.` : "";
  }
  if (left === 0) return `Counted ${read} of ${leagues.length} leagues.`;
  return `Reading ${leagues.length - left + 1} of ${leagues.length} leagues…`;
}
