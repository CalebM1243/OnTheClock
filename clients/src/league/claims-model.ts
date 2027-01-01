/**
 * My claims (issue #3123): a list for waiver night, worked out from its own lines and nothing
 * else. It never says how likely a claim is, and never makes one. No browser globals here.
 */

export interface ClaimLine {
  /** The player claimed. A list holds him once. */
  readonly id: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
  /** `null` in a league without waiver money. */
  readonly bid: number | null;
  readonly drop: { readonly id: string; readonly name: string } | null;
  /** "Only if I don't get ...": the id of a line above this one. */
  readonly after: string | null;
}

/** What is known of the league; `null` where the page doesn't say. */
export interface ClaimFacts {
  readonly budgetLeft: number | null;
  readonly roster: ReadonlySet<string>;
  /** Players the roster holds, injured reserve aside. */
  readonly spots: number | null;
  readonly minBid: number;
}

/** A list is short; the sums below try every way it could go. */
export const MOST_LINES = 12;

/** A line can only point up: any other tie is undone, and its line's name is said. */
export function untie(lines: readonly ClaimLine[]): {
  readonly lines: readonly ClaimLine[];
  readonly untied: readonly string[];
} {
  const above = new Set<string>();
  const untied: string[] = [];
  const next = lines.map((line) => {
    const ok = line.after === null || above.has(line.after);
    above.add(line.id);
    if (ok) return line;
    untied.push(line.name);
    return { ...line, after: null };
  });
  return { lines: next, untied };
}

export function addLine(lines: readonly ClaimLine[], line: ClaimLine): readonly ClaimLine[] {
  if (lines.length >= MOST_LINES || lines.some((l) => l.id === line.id)) return lines;
  return [...lines, line];
}

export function removeLine(lines: readonly ClaimLine[], id: string): ReturnType<typeof untie> {
  return untie(lines.filter((l) => l.id !== id));
}

/** The line `id` put at place `to`, counted from 0. */
export function moveLine(
  lines: readonly ClaimLine[],
  id: string,
  to: number,
): ReturnType<typeof untie> {
  const line = lines.find((l) => l.id === id);
  if (line === undefined) return { lines, untied: [] };
  const rest = lines.filter((l) => l.id !== id);
  const at = Math.max(0, Math.min(rest.length, to));
  return untie([...rest.slice(0, at), line, ...rest.slice(at)]);
}

export function changeLine(
  lines: readonly ClaimLine[],
  id: string,
  changes: Partial<Omit<ClaimLine, "id">>,
): readonly ClaimLine[] {
  return untie(lines.map((l) => (l.id === id ? { ...l, ...changes } : l))).lines;
}

/** The ids above `line` that it waits on, one tie after another. */
function waitsOn(lines: readonly ClaimLine[], line: ClaimLine): ReadonlySet<string> {
  const found = new Set<string>();
  let at: string | null = line.after;
  while (at !== null && !found.has(at)) {
    found.add(at);
    at = lines.find((l) => l.id === at)?.after ?? null;
  }
  return found;
}

/** For each line, a bit for every line it can't be won together with: one it is tied to,
 * or one that uses the same drop (a player is dropped once). */
function clashes(lines: readonly ClaimLine[]): number[] {
  const chains = lines.map((l) => waitsOn(lines, l));
  return lines.map((a, i) =>
    lines.reduce((bits, b, j) => {
      const tied = chains[i]?.has(b.id) === true || chains[j]?.has(a.id) === true;
      const same = a.drop !== null && a.drop.id === b.drop?.id;
      return i !== j && (tied || same) ? bits | (1 << j) : bits;
    }, 0),
  );
}

export interface Could {
  /** The most money the list could spend. */
  readonly spend: number;
  /** The most players it could add. */
  readonly adds: number;
  /** The roster's size after that, `null` while its limit is unknown. */
  readonly size: number | null;
}

/** What winning exactly the lines of `set` (a bit each) would come to; `null` when two of
 * them can't both be won. */
function won(
  lines: readonly ClaimLine[],
  against: readonly number[],
  set: number,
): { readonly money: number; readonly count: number; readonly free: number } | null {
  let money = 0;
  let count = 0;
  let free = 0;
  for (const [i, line] of lines.entries()) {
    if ((set & (1 << i)) === 0) continue;
    if ((set & (against[i] ?? 0)) !== 0) return null;
    money += line.bid ?? 0;
    count += 1;
    free += line.drop === null ? 1 : 0;
  }
  return { money, count, free };
}

export function couldHappen(lines: readonly ClaimLine[], facts: ClaimFacts): Could {
  const some = lines.slice(0, MOST_LINES);
  const against = clashes(some);
  const room = facts.spots === null ? Infinity : Math.max(0, facts.spots - facts.roster.size);
  let spend = 0;
  let adds = 0;
  let grew = 0;
  for (let set = 1; set < 1 << some.length; set++) {
    const way = won(some, against, set);
    if (way === null || way.free > room) continue;
    spend = Math.max(spend, way.money);
    if (way.count > adds || (way.count === adds && way.free > grew)) {
      adds = way.count;
      grew = way.free;
    }
  }
  const size = facts.spots === null ? null : facts.roster.size + grew;
  return { spend, adds, size };
}

export type Fault =
  | { readonly kind: "money"; readonly left: number }
  | { readonly kind: "same-drop"; readonly upper: string; readonly drop: string }
  | { readonly kind: "drop-gone"; readonly drop: string }
  | { readonly kind: "no-room" }
  | { readonly kind: "low-bid"; readonly least: number };

/** What is wrong with each line, by id. */
export function faults(
  lines: readonly ClaimLine[],
  facts: ClaimFacts,
): ReadonlyMap<string, readonly Fault[]> {
  const left = facts.budgetLeft;
  const over = left !== null && couldHappen(lines, facts).spend > left;
  return new Map(
    lines.map((line, i) => {
      const found: Fault[] = [];
      const { bid, drop } = line;
      if (left !== null && bid !== null && (bid > left || over))
        found.push({ kind: "money", left });
      if (bid !== null && bid < facts.minBid) found.push({ kind: "low-bid", least: facts.minBid });
      if (drop !== null) {
        const chain = waitsOn(lines, line);
        const upper = lines.slice(0, i).find((l) => l.drop?.id === drop.id && !chain.has(l.id));
        if (upper !== undefined) {
          found.push({ kind: "same-drop", upper: upper.name, drop: drop.name });
        }
        if (!facts.roster.has(drop.id)) found.push({ kind: "drop-gone", drop: drop.name });
      } else if (facts.spots !== null && facts.roster.size >= facts.spots) {
        found.push({ kind: "no-room" });
      }
      return [line.id, found];
    }),
  );
}

export function faultText(fault: Fault, site: string): string {
  switch (fault.kind) {
    case "money":
      return `More than your $${fault.left} if everything here is won.`;
    case "same-drop":
      return `Also drops ${fault.drop}, like the claim for ${fault.upper}: once that one goes through, this one may not. Tie them, or check the order on ${site}.`;
    case "drop-gone":
      return `${fault.drop} isn't on your roster any more.`;
    case "no-room":
      return "No room on your roster: choose who to drop.";
    case "low-bid":
      return `The league's smallest bid is $${fault.least}.`;
  }
}

/** One line as the step to type in. */
export function stepWords(line: ClaimLine, lines: readonly ClaimLine[]): string {
  const drop = line.drop === null ? "" : `, drop ${line.drop.name}`;
  const bid = line.bid === null ? "" : `, bid $${line.bid}`;
  const upper = lines.find((l) => l.id === line.after);
  const only = upper === undefined ? "" : ` (only if you don't get ${upper.name})`;
  return `Claim ${line.name}${drop}${bid}${only}`;
}

export type Result = "won" | "lost" | null;

/** How each line came out: by the page's own claim results where there are some, else by
 * whether he is on your roster now. `null` where that says nothing. */
export function results(
  lines: readonly ClaimLine[],
  roster: ReadonlySet<string>,
  claims: readonly { readonly playerId: string; readonly won: boolean }[] | null,
): ReadonlyMap<string, Result> {
  return new Map(
    lines.map((line) => {
      const said = claims?.filter((c) => c.playerId === line.id) ?? [];
      if (said.some((c) => c.won) || roster.has(line.id)) return [line.id, "won"];
      if (said.length > 0) return [line.id, "lost"];
      // Another claim or a move of yours used the drop: this one can no longer go through.
      const gone = claims !== null && line.drop !== null && !roster.has(line.drop.id);
      return [line.id, gone ? "lost" : null];
    }),
  );
}
