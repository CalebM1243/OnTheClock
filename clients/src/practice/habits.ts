/**
 * What the finished practice drafts say about how you draft (issue #2066). Pure: it is all
 * worked out from the kept list, so clearing the list clears this too.
 */
import type { PastDraft, PastPlayer } from "./past-list";

/** Fewer drafts of one kind than this say nothing about a habit. */
export const ENOUGH = 3;
/** The rounds "how you start" is made of. */
const OPENING = 3;
/** The most ways of starting shown when several are as usual as each other. */
const STARTS = 3;

export interface Kind {
  readonly kind: string;
  readonly label: string;
  readonly auction: boolean;
}

export interface Taken {
  readonly key: string;
  /** As he was kept in the newest draft he was in. */
  readonly player: PastPlayer;
  readonly count: number;
  /** The earliest and the latest pick, or the lowest and the highest price. */
  readonly from: string;
  readonly to: string;
}

export interface Start {
  /** "RB, WR, WR" */
  readonly positions: string;
  readonly count: number;
}

export interface SpotResults {
  readonly slot: number;
  /** Newest first, as the grades were given: never averaged. */
  readonly results: readonly { readonly grade: string; readonly playoffs: number | null }[];
}

export interface Habits {
  /** Drafts counted. */
  readonly drafts: number;
  /** Drafts not counted: "Finish for me" took too much of the team. */
  readonly leftOut: number;
  /** Some of those started at a later round. */
  readonly leftOutPart: boolean;
  readonly auction: boolean;
  /** Players taken more than once, most often first. */
  readonly players: readonly Taken[];
  /** The most usual start or starts; empty when no two drafts started alike. */
  readonly starts: readonly Start[];
  readonly spots: readonly SpotResults[];
}

/** The kinds of draft kept, the newest draft's first. */
export function kindsOf(past: readonly PastDraft[]): readonly Kind[] {
  const seen = new Map<string, Kind>();
  for (const d of [...past].sort((a, b) => b.at - a.at))
    if (!seen.has(d.kind)) seen.set(d.kind, { kind: d.kind, label: d.label, auction: d.auction });
  const names = [...seen.values()].map((k) => ({
    ...k,
    label: k.auction ? `${k.label} · Auction` : k.label,
  }));
  return names.map((k, i) => {
    const before = names.slice(0, i).filter((other) => other.label === k.label).length;
    return before === 0 ? k : { ...k, label: `${k.label} (${before + 1})` };
  });
}

/** Mostly your own: a draft "Finish for me" took over says little about you. */
const yours = (d: PastDraft): boolean => d.from === undefined && d.helped * 3 <= d.team.length;

const byName = (p: PastPlayer): string => `${p.name}|${p.position ?? ""}`;

/** A pick ("2.04") or a price ("$21") as a number that sorts the way it reads. */
function place(at: string): number {
  if (at.startsWith("$")) return Number(at.slice(1)) || 0;
  const [round = "0", pick = "0"] = at.split(".");
  return (Number(round) || 0) * 1000 + (Number(pick) || 0);
}

/** Each player taken more than once. He is known by his id; a draft kept without one is
 * matched by name and position. */
function takenIn(drafts: readonly PastDraft[]): readonly Taken[] {
  const ids = new Map<string, string>();
  for (const p of drafts.flatMap((d) => d.team))
    if (p.playerId !== null) ids.set(byName(p), p.playerId);
  const found = new Map<string, { player: PastPlayer; at: string[] }>();
  for (const d of drafts) {
    const here = new Set<string>();
    for (const player of d.team) {
      const key = player.playerId ?? ids.get(byName(player)) ?? byName(player);
      if (here.has(key)) continue;
      here.add(key);
      const known = found.get(key);
      if (known === undefined) found.set(key, { player, at: [player.at] });
      else known.at.push(player.at);
    }
  }
  return [...found]
    .filter(([, { at }]) => at.length > 1)
    .map(([key, { player, at }]) => {
      const sorted = [...at].sort((a, b) => place(a) - place(b));
      return {
        key,
        player,
        count: at.length,
        from: sorted[0] ?? player.at,
        to: sorted[sorted.length - 1] ?? player.at,
      };
    })
    .sort(
      (a, b) => b.count - a.count || earliness(a, b) || a.player.name.localeCompare(b.player.name),
    );
}

/** Among players taken as often: the earlier pick first, or the higher price. */
function earliness(a: Taken, b: Taken): number {
  const auction = a.from.startsWith("$");
  return auction ? place(b.to) - place(a.to) : place(a.from) - place(b.from);
}

/** The positions of the first three picks, or of the three biggest buys; null when the
 * team kept doesn't have them. */
function opening(d: PastDraft): string | null {
  const first = [...d.team]
    .sort((a, b) => (d.auction ? place(b.at) - place(a.at) : place(a.at) - place(b.at)))
    .slice(0, OPENING);
  if (first.length < OPENING || first.some((p) => p.position === null)) return null;
  return first.map((p) => p.position).join(", ");
}

function startsOf(drafts: readonly PastDraft[]): readonly Start[] {
  const counts = new Map<string, number>();
  for (const d of drafts) {
    const positions = opening(d);
    if (positions !== null) counts.set(positions, (counts.get(positions) ?? 0) + 1);
  }
  const most = Math.max(0, ...counts.values());
  if (most < 2) return [];
  return [...counts]
    .filter(([, count]) => count === most)
    .slice(0, STARTS)
    .map(([positions, count]) => ({ positions, count }));
}

function spotsOf(drafts: readonly PastDraft[]): readonly SpotResults[] {
  const spots = new Map<number, SpotResults["results"][number][]>();
  for (const { slot, grade, playoffs } of drafts) {
    const results = spots.get(slot) ?? [];
    results.push({ grade, playoffs });
    spots.set(slot, results);
  }
  return [...spots].sort(([a], [b]) => a - b).map(([slot, results]) => ({ slot, results }));
}

/** The habits in the drafts of one kind. */
export function habitsOf(past: readonly PastDraft[], kind: string): Habits {
  const all = past.filter((d) => d.kind === kind).sort((a, b) => b.at - a.at);
  const drafts = all.filter(yours);
  const auction = drafts.some((d) => d.auction);
  return {
    drafts: drafts.length,
    leftOut: all.length - drafts.length,
    leftOutPart: all.some((d) => d.from !== undefined),
    auction,
    players: takenIn(drafts),
    starts: startsOf(drafts),
    spots: auction ? [] : spotsOf(drafts),
  };
}
