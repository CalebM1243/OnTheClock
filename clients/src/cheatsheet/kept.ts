/**
 * Who a keeper league's sheet can't draft: the players the league says are kept, and the
 * person's own from the Keepers page. A kept player stays in his tier, marked, and is left
 * out of the picks and the money plan. Display only: no number on the sheet changes. Pure.
 */
import { bareId } from "../core/player-id";
import type { Keeping } from "../league/keeping";
import type { KeeperPick } from "../site/keepers-mine";
import type { Row } from "./sheet";

export interface SheetKeepers {
  /** Bare ids of the players the league says are kept. */
  readonly league: ReadonlySet<string>;
  /** The person's own, as the Keepers page advised. */
  readonly mine: readonly KeeperPick[];
  /** The league has not set its keepers yet. */
  readonly unset: boolean;
  /** Says that the league was read a while ago; "" for a fresh read. */
  readonly old: string;
}

/** `null` for a league that keeps nobody from year to year. Once the league lists one of
 * the advised players its word goes for the rest: the person set something else. */
export function keepersOf(
  read: (Keeping & { readonly old?: string }) | null,
  advised: readonly KeeperPick[],
): SheetKeepers | null {
  if (read === null) return null;
  const league = new Set(read.kept.map(bareId));
  const listed = advised.filter((p) => league.has(bareId(p.player)));
  const mine = listed.length > 0 ? listed : advised;
  return { league, mine, unset: read.unset, old: read.old ?? "" };
}

/** The rows, each kept player saying whose he is. */
export function markKept(rows: readonly Row[], keepers: SheetKeepers | null): readonly Row[] {
  if (keepers === null) return rows;
  const mine = new Set(keepers.mine.map((p) => bareId(p.player)));
  return rows.map((row) => {
    const id = bareId(row.id);
    if (mine.has(id)) return { ...row, kept: "yours" as const };
    return keepers.league.has(id) ? { ...row, kept: "league" as const } : row;
  });
}

/** Your own keepers of an auction that the draft doesn't hold yet: each takes a spot and his
 * keeper price (`round` on the Keepers page's answer) out of what is left to spend. */
export function owedKeepers(
  keepers: SheetKeepers | null,
  rows: readonly Row[],
  onBoard: ReadonlySet<string>,
) {
  return (keepers?.mine ?? [])
    .filter((k) => !onBoard.has(bareId(k.player)))
    .map((k) => ({
      id: k.player,
      name: k.name,
      team: rows.find((r) => bareId(r.id) === bareId(k.player))?.team ?? null,
      position: k.position as Row["position"],
      paid: k.round,
    }));
}

export const keptWord = (row: Row): string => (row.kept === "yours" ? "your keeper" : "kept");

/** The picks left after your keepers have taken their rounds: with two picks in a round the
 * later one is spent. `onBoard`: players the draft already holds, whose pick is gone. */
export function afterKeepers<T extends { readonly round: number }>(
  picks: readonly T[],
  keepers: SheetKeepers | null,
  onBoard: ReadonlySet<string>,
): { readonly left: readonly T[]; readonly spent: readonly KeeperPick[] } {
  const left = [...picks];
  const spent: KeeperPick[] = [];
  for (const keeper of keepers?.mine ?? []) {
    if (onBoard.has(bareId(keeper.player))) continue;
    const at = left.map((p) => p.round).lastIndexOf(keeper.round);
    if (at < 0) continue;
    left.splice(at, 1);
    spent.push(keeper);
  }
  return { left, spent: spent.sort((a, b) => a.round - b.round) };
}

/** What the sheet says about keepers, above the players. */
export function keptLines(
  keepers: SheetKeepers,
  rows: readonly Row[],
  spent: readonly KeeperPick[],
  owed: readonly { readonly paid: number }[] = [],
): readonly string[] {
  const count = rows.filter((row) => row.kept !== undefined).length;
  const marked =
    count === 0
      ? []
      : [`${count} kept ${count === 1 ? "player is" : "players are"} marked: don't plan on them.`];
  const yours = rows.some((row) => row.kept === "yours")
    ? ["Your keepers are the Keepers page's last answer."]
    : [];
  const rounds = spent.map((k) => `Round ${k.round} goes to keeping ${k.name}.`);
  const cost = owed.reduce((sum, k) => sum + k.paid, 0);
  const money = cost > 0 ? [`Your keepers cost $${cost} of your money.`] : [];
  const unset = keepers.unset ? ["Your league hasn't set its keepers yet."] : [];
  return [
    ...marked,
    ...yours,
    ...rounds,
    ...money,
    ...unset,
    ...(keepers.old ? [keepers.old] : []),
  ];
}
