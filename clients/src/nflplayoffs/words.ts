/** The bracket page's sentences, and whose players are whose. */
import type {
  NflPlayoffsOut,
  PlayoffGameOut,
  PlayoffMineOut,
  PlayoffRoundOut,
} from "../core/api.gen";
import { kickoffHeading } from "../league/nfl-words";

export const WAITING =
  "The bracket appears once the playoffs are set, after the last regular-season games.";

export const LIVE_MS = 30_000;
export const QUIET_MS = 10 * 60_000;

/** How long until a page asks again: half a minute while a game is on or due. */
export function askAgainIn(playoffs: NflPlayoffsOut, now: number): number {
  const live = playoffs.rounds
    .flatMap((r) => r.games)
    .some(
      (g) =>
        g.state === "on" ||
        (g.state === "before" && g.kickoff !== null && Date.parse(g.kickoff) - now < LIVE_MS),
    );
  return live ? LIVE_MS : QUIET_MS;
}

export const CONFERENCES = ["AFC", "NFC"] as const;
/** Games in each conference, round by round; the Super Bowl has no conference. */
const PER_CONFERENCE = [3, 2, 1] as const;

export interface Column {
  readonly key: string;
  readonly round: number;
  readonly heading: string;
  readonly games: readonly PlayoffGameOut[];
  readonly unknown: number;
}

/** The bracket from both sides to the middle: the AFC's rounds, the Super Bowl, then the
 * NFC's the other way round. */
export function columns(rounds: readonly PlayoffRoundOut[]): readonly Column[] {
  const side = (conference: string): Column[] =>
    PER_CONFERENCE.flatMap((count, n) => {
      const round = rounds[n];
      if (round === undefined) return [];
      const games = round.games.filter((g) => g.conference === conference);
      return [
        {
          key: `${conference}-${n}`,
          round: n,
          heading: `${conference} ${n === 2 ? "championship" : round.name.toLowerCase()}`,
          games,
          unknown: Math.max(0, count - games.length),
        },
      ];
    });
  const final = rounds[3];
  const middle: Column[] =
    final === undefined
      ? []
      : [
          {
            key: "final",
            round: 3,
            heading: final.name,
            games: final.games,
            unknown: final.toBeDecided,
          },
        ];
  return [...side("AFC"), ...middle, ...side("NFC").reverse()];
}

/** "Saturday 3:30 PM · FOX", "Q3 4:12 · CBS", "Final". */
export function gameLine(game: PlayoffGameOut): string {
  if (game.state === "postponed") return "Postponed";
  if (game.state === "canceled") return "Canceled";
  if (game.state === "over") return "Final";
  const first = game.state === "on" ? (game.time ?? "On now") : kickoffHeading(game.kickoff);
  return [first, game.channel].filter((part) => part !== null).join(" · ");
}

const plain = (name: string): string =>
  name
    .toLowerCase()
    .replace(/\b(jr|sr|ii|iii|iv|v)\b\.?/g, "")
    .replace(/[^\p{L}]/gu, "");

/** One key for a player, whichever platform named him. A defense is its club. */
export const keyOf = (p: { name: string; position: string; team: string }): string =>
  p.position === "DEF" ? `DEF ${p.team}` : `${plain(p.name)} ${p.team}`;

/** The clubs still playing: those in the bracket less those beaten. */
export function alive(playoffs: NflPlayoffsOut): ReadonlySet<string> {
  const games = playoffs.rounds.flatMap((r) => r.games);
  const clubs = new Set([...playoffs.weekOff, ...games.flatMap((g) => [g.away, g.home])]);
  for (const g of games) if (g.winner !== null) clubs.delete(g.winner === g.home ? g.away : g.home);
  return clubs;
}

/** "3 of your players are still in it". */
export function stillIn(playoffs: NflPlayoffsOut, mine: readonly PlayoffMineOut[]): string {
  const clubs = alive(playoffs);
  const count = mine.filter((p) => clubs.has(p.team)).length;
  if (count === 0) return "None of your players is still in it.";
  return count === 1
    ? "1 of your players is still in it."
    : `${String(count)} of your players are still in it.`;
}
