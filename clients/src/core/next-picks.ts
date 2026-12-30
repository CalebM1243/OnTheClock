/** Whom the person would probably get next, after the best pick and after each player
 * level with it: what the server's whole-draft check took at the two turns that follow
 * (`nextPicks` of the advice). Shown only: nothing is ordered by it. */
import type { NextPicks, Position, ServedAdvice } from "./api.gen";
import { pickLabel } from "./format";
import { surname, type AdviceView } from "./view";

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
  /** What the fold says closed: one sentence, or a line for each answer. */
  readonly says: readonly string[];
  /** The draft it is about: the fold, once opened, stays open for it. */
  readonly draftId: string;
}

const PAIR = "You pick again right after: you can have two of them.";

const A_POSITION: Readonly<Record<string, string>> = {
  QB: "a quarterback",
  RB: "a running back",
  WR: "a wide receiver",
  TE: "a tight end",
  K: "a kicker",
  DEF: "a defense",
};

/** "Either way, probably a tight end next.", or a line for each answer: "Judkins: then a
 * tight end." */
function saysNext(rows: readonly NextRow[]): readonly string[] {
  const byWords = new Map<string, string[]>();
  for (const { name, position, turns } of rows) {
    const words = A_POSITION[turns[0]?.position ?? ""];
    if (words === undefined) continue;
    byWords.set(words, [...(byWords.get(words) ?? []), surname(name, position)]);
  }
  const [first] = byWords;
  if (
    first !== undefined &&
    byWords.size === 1 &&
    first[1].length === rows.length &&
    rows.length > 1
  ) {
    const lead = rows.length === 2 ? "Either way" : "Whoever you take";
    return [`${lead}, probably ${first[0]} next.`];
  }
  return [...byWords].map(([words, names]) => `${names.join(" or ")}: then ${words}.`);
}

/** At two picks in a row: whether each player, taken now, is always followed by another of
 * them. Then the next turn says nothing but that. */
function twoOfThem(rows: readonly NextRow[], nextPickNo: number): boolean {
  return (
    rows.length > 1 &&
    rows.every(({ playerId, turns: [turn] }) => {
      const taken = turn?.players[0];
      if (turn?.pickNo !== nextPickNo || taken?.times !== turn.runs) return false;
      return taken.playerId !== playerId && rows.some((row) => row.playerId === taken.playerId);
    })
  );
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
  if (rows.length === 0) return view;
  const { draftId, pickNo } = served.advice;
  const after = pickNo === null ? null : pickNo + 1;
  if (after === null || !twoOfThem(rows, after)) {
    return { ...view, next: { rows, says: saysNext(rows), draftId } };
  }
  const later = rows.map((row) => ({ ...row, turns: row.turns.filter((t) => t.pickNo !== after) }));
  return { ...view, next: { rows: later, says: [PAIR], draftId } };
}
