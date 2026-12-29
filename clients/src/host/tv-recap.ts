/** The hosted draft's round summary and closing screen. */
import type { Recap, TeamStart, TvPick } from "../site/tv-round";
import { type Draft, onClock, ownerOf, queue, roundOf, teamName } from "./model";

const FIRSTS: Readonly<Record<string, string>> = {
  QB: "quarterback",
  RB: "running back",
  WR: "receiver",
  TE: "tight end",
  K: "kicker",
  DEF: "defense",
};

const playerAt = (draft: Draft, pickNo: number) => draft.picks[pickNo]?.player;

export function tvPick(draft: Draft, pickNo: number): TvPick {
  const { id = "", name = "", position = null, team = null } = playerAt(draft, pickNo) ?? {};
  const owner = teamName(draft.setup, ownerOf(draft, pickNo));
  return { no: pickNo, team: owner, id, name, position, club: team };
}

/** The picks made, lowest number first. */
const madeIn = (draft: Draft): number[] =>
  Object.keys(draft.picks)
    .map(Number)
    .sort((a, b) => a - b);

/** The round the latest pick finished, or null. Keepers entered ahead don't count. */
export function doneRound(draft: Draft): number | null {
  if (draft.log.length === 0) return null;
  const round = roundOf(draft.setup, Math.max(...draft.log));
  const teams = draft.setup.teams.length;
  const full = Array.from({ length: teams }, (_, at) => (round - 1) * teams + at + 1).every(
    (n) => draft.picks[n] !== undefined,
  );
  return full ? round : null;
}

/** What names the screen now due: a finished round, the finished draft, or none. */
export function dueKey(draft: Draft): string | null {
  if (onClock(draft) === null) return "end";
  const round = doneRound(draft);
  return round === null ? null : `round ${round}`;
}

/** "First tight end: Al End, Aces", for a position first taken in this round. */
function firsts(draft: Draft, round: number): string[] {
  if (round === 1) return [];
  const teams = draft.setup.teams.length;
  const seen = new Set<string>();
  const lines: string[] = [];
  for (const n of madeIn(draft).filter((n) => n <= round * teams)) {
    const { position, name, team } = tvPick(draft, n);
    const word = FIRSTS[position ?? ""];
    if (word === undefined || seen.has(word)) continue;
    seen.add(word);
    if (roundOf(draft.setup, n) === round) {
      lines.push(`First ${word}: ${name}, ${team}`);
    }
  }
  return lines;
}

export function recapOf(draft: Draft, round: number): Recap {
  return {
    round,
    picks: madeIn(draft)
      .filter((n) => roundOf(draft.setup, n) === round)
      .map((n) => tvPick(draft, n)),
    next: queue(draft, 3).map((n) => teamName(draft.setup, ownerOf(draft, n))),
    firsts: firsts(draft, round),
  };
}

/** Every team's first three picks. */
export function startsOf(draft: Draft): TeamStart[] {
  return draft.setup.teams.map((name, team) => ({
    name,
    picks: madeIn(draft)
      .filter((n) => ownerOf(draft, n) === team)
      .slice(0, 3)
      .map((n) => tvPick(draft, n)),
  }));
}
