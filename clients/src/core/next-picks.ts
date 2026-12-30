/** Whom the person would probably get next, after the best pick and after each player
 * level with it: what the server's whole-draft check took at the two turns that follow
 * (`nextPicks` of the advice). Shown only: nothing is ordered by it. */
import type { NextPicks, Position, ServedAdvice } from "./api.gen";
import { pickLabel } from "./format";
import type { AdviceView } from "./view";

/** The most players of a toss-up it is said for: as many as the card draws. */
const MOST = 3;

export interface NextTurnView {
  readonly pickNo: number;
  /** "6.08". */
  readonly label: string;
  /** The position taken most, and in how many of `runs` tries. */
  readonly position: Position;
  readonly times: number;
  readonly runs: number;
  /** Its players taken most, the most first. */
  readonly players: NextPicks["turns"][number]["players"];
}

export interface NextRow {
  readonly playerId: string;
  readonly name: string;
  readonly position: Position | null;
  readonly turns: readonly NextTurnView[];
}

export interface NextView {
  /** The best pick first, then the players level with it. */
  readonly rows: readonly NextRow[];
  /** "Either way, probably a tight end next." when every one of them leads to the same
   * position; else null. */
  readonly same: string | null;
}

const A_POSITION: Readonly<Record<string, string>> = {
  QB: "a quarterback",
  RB: "a running back",
  WR: "a wide receiver",
  TE: "a tight end",
  K: "a kicker",
  DEF: "a defense",
};

function sameNext(rows: readonly NextRow[]): string | null {
  const [first] = rows;
  const next = first?.turns[0];
  if (next === undefined || rows.length < 2) return null;
  const all = rows.every(({ turns: [turn] }) => turn?.position === next.position);
  const words = A_POSITION[next.position];
  if (!all || words === undefined) return null;
  return `${rows.length === 2 ? "Either way" : "Whoever you take"}, probably ${words} next.`;
}

/** The view with it, once the answer for the person's turn is final; else as it was. An
 * older server sends none. */
export function withNextPicks(view: AdviceView, served: ServedAdvice, teams: number): AdviceView {
  const sent = served.advice.advice.nextPicks ?? [];
  const final = view.fresh && view.pending === null && served.advice.onTheClock;
  if (sent.length === 0 || !final || view.best === null) return view;
  const ids = [view.best.playerId, ...view.best.level].slice(0, MOST);
  const rows = ids.flatMap((id): NextRow[] => {
    const row = view.listed.find((one) => one.playerId === id);
    const turns = sent.find((one) => one.playerId === id)?.turns ?? [];
    if (row === undefined || turns.length === 0) return [];
    return [
      {
        playerId: id,
        name: row.name,
        position: row.position,
        turns: turns.map((turn) => ({ ...turn, label: pickLabel(turn.pickNo, teams) })),
      },
    ];
  });
  return rows.length === 0 ? view : { ...view, next: { rows, same: sameNext(rows) } };
}
