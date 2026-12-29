/** A person's own notes on their leaguemates (#3047), in words. They are what the person
 * says, never what we measured, and they change no number. */
import type { MateMark, MateNote } from "../core/api.gen";
import { clubOf } from "../teams/clubs";

export type MarkKind = MateMark["kind"];

/** The most the server keeps (`board/mates.py`). */
export const MAX_MATE_NOTE = 280;
export const MAX_MARKS = 3;

export const MARKS: readonly { readonly kind: MarkKind; readonly words: string }[] = [
  { kind: "qb_early", words: "Takes a quarterback early" },
  { kind: "qb_waits", words: "Waits on quarterback" },
  { kind: "rookies", words: "Loves rookies" },
  { kind: "site_list", words: "Drafts from the site's list" },
  { kind: "reaches", words: "Always reaches for…" },
];

/** Two marks that can't both be true of one person. */
const AGAINST: Partial<Record<MarkKind, MarkKind>> = { qb_early: "qb_waits", qb_waits: "qb_early" };

export function markWords(mark: MateMark): string {
  if (mark.kind !== "reaches") return MARKS.find((m) => m.kind === mark.kind)?.words ?? "";
  const club = mark.club ? clubOf(mark.club) : null;
  return `Always reaches for ${mark.player ?? club?.name ?? mark.club ?? ""}`;
}

type Said = Pick<MateNote, "note" | "marks">;

/** All of it in one line: "Loves rookies · Wants Smith in round 3". */
export const saidWords = (said: Said): string =>
  [...said.marks.map(markWords), said.note].filter((words) => words !== "").join(" · ");

/** The marks with one pressed or let go; never more than the server keeps. */
export function toggled(marks: readonly MateMark[], mark: MateMark): readonly MateMark[] {
  if (marks.some((m) => m.kind === mark.kind)) return marks.filter((m) => m.kind !== mark.kind);
  const left = marks.filter((m) => m.kind !== AGAINST[mark.kind]);
  return left.length >= MAX_MARKS ? marks : [...left, mark];
}

export const canAdd = (marks: readonly MateMark[], kind: MarkKind): boolean =>
  marks.length < MAX_MARKS || marks.some((m) => m.kind === kind || m.kind === AGAINST[kind]);
