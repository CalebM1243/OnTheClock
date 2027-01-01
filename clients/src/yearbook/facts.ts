/** What the book says, from what the League pages already worked out. */
import type { CardMoveOut, CardPlayerOut, TransactionCard } from "../core/api.gen";
import { teamLabel } from "../league/names";
import type { SeasonGame } from "../league/season-games";
import { season, type Season } from "../league/week-by-week";

export const WORD = { W: "W", L: "L", T: "T" } as const;

/** Every team's scores week by week; `null` where the card can't say. */
export function seasonOf(card: TransactionCard): Season | null {
  if (card.luck === null || card.regret === null) return null;
  const made = season(card.luck, card.regret);
  return made.weeks.length === 0 ? null : made;
}

export interface Trade {
  readonly week: number;
  readonly team: number;
  readonly from: number | null;
  readonly gets: readonly CardPlayerOut[];
  readonly gain: number;
}

const sides = (moves: readonly CardMoveOut[]): Trade[] =>
  moves.flatMap((move) =>
    move.unrated === true
      ? []
      : move.sides.map((side) => ({
          week: move.week,
          team: side.team,
          from: move.sides.find((other) => other.team !== side.team)?.team ?? null,
          gets: side.getsPlayers,
          gain: side.gain,
        })),
  );

export const BEST = 5;

/** The trade sides that gained most, best first. */
export const bestTrades = (card: TransactionCard): Trade[] =>
  sides(card.moves.filter((m) => m.kind === "trade"))
    .filter((t) => t.gain > 0)
    .sort((a, b) => b.gain - a.gain)
    .slice(0, BEST);

/** The waiver claims and free agent adds that gained most. */
export const bestPickups = (card: TransactionCard, team?: number): Trade[] =>
  sides(card.moves.filter((m) => m.kind !== "trade"))
    .filter((t) => t.gain > 0 && (team === undefined || t.team === team))
    .sort((a, b) => b.gain - a.gain)
    .slice(0, BEST);

export const namesOf = (players: readonly CardPlayerOut[]): string =>
  players.map((p) => p.name).join(", ");

export interface Against {
  readonly team: number;
  readonly wins: number;
  readonly losses: number;
  readonly ties: number;
}

/** One team's record against each other team it played. */
export function againstEach(games: readonly SeasonGame[]): Against[] {
  const found = new Map<number, Against>();
  for (const game of games) {
    const was = found.get(game.opponent) ?? {
      team: game.opponent,
      wins: 0,
      losses: 0,
      ties: 0,
    };
    found.set(game.opponent, {
      ...was,
      wins: was.wins + (game.result === "W" ? 1 : 0),
      losses: was.losses + (game.result === "L" ? 1 : 0),
      ties: was.ties + (game.result === "T" ? 1 : 0),
    });
  }
  return [...found.values()].sort((a, b) => a.team - b.team);
}

export const tally = (r: { wins: number; losses: number; ties: number }): string =>
  `${r.wins}-${r.losses}${r.ties > 0 ? `-${r.ties}` : ""}`;

/** The lines to paste into the league's chat; a line with nothing to say is left out. */
export function chatLines(book: {
  readonly card: TransactionCard;
  readonly champion: string | null;
  readonly highest: string | null;
  readonly pick: string | null;
}): string {
  const { card, champion, highest, pick } = book;
  const label = (team: number): string => teamLabel(card.teamNames, team);
  const top = [...(card.luck?.teams ?? [])].sort(
    (a, b) => b.wins + b.ties / 2 - (a.wins + a.ties / 2) || b.pointsFor - a.pointsFor,
  )[0];
  const trade = bestTrades(card)[0];
  return [
    champion === null ? null : `Champion: ${champion}`,
    top === undefined ? null : `Best record: ${label(top.team)}, ${tally(top)}`,
    highest === null ? null : `Highest score: ${highest}`,
    pick === null ? null : `Best pick: ${pick}`,
    trade === undefined
      ? null
      : `Best trade: ${label(trade.team)} got ${namesOf(trade.gets)} in week ${trade.week}`,
  ]
    .filter((line) => line !== null)
    .join("\n");
}
