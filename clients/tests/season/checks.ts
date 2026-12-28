/** What makes a page wrong in the short season, and the faults that are already filed. */

export interface Known {
  /** The GitHub issue. */
  readonly issue: number;
  readonly moment: string;
  /** The page to open, under the app's address. */
  readonly path: string;
  /** Present while the fault is there. */
  readonly pattern: RegExp;
  readonly says: string;
}

/** When one of these is fixed, the run fails until its line is removed, so the list can't
 * go stale. Then add the moment that proves the fix (see README.md). */
export const KNOWN: readonly Known[] = [];

/** Faults that were fixed: the run fails if one comes back. */
export const FIXED: readonly Known[] = [
  {
    issue: 1315,
    moment: "after the final",
    path: "/app/",
    pattern: /Get ready:/,
    says: "the Draft page still counts down to a draft that is over",
  },
  {
    issue: 1313,
    moment: "next August",
    path: "/app/league/",
    pattern: /This season is over(?![\s\S]*(this year|new season))/i,
    says: "nothing leads to this year's league",
  },
  {
    issue: 2124,
    moment: "next August",
    path: "/app/league/#nfl-games",
    pattern: /season is over/i,
    says: "NFL games says the season is over before it starts",
  },
];

const BROKEN = /NaN|undefined|\[object|Infinity/;
/** The NFL has 18 weeks. */
const NO_SUCH_WEEK = /\bweek (0|19|[2-9]\d)\b/i;

/** What no page may say at a time of the year. */
const NOT_THEN: Readonly<Record<string, RegExp>> = {
  before: /season is over/i,
  over: /\bthis week\b|\btonight\b|\bkickoff in\b/i,
  season: NO_SUCH_WEEK,
};

export interface Seen {
  readonly moment: string;
  readonly tab: string;
  readonly text: string;
  readonly sidewaysPixels: number;
  /** Before the season, after it, or neither. */
  readonly when?: "before" | "season" | "over";
  /** What the This week page must say, to show it knows the time of year. */
  readonly expect?: RegExp;
}

export function faultsOnPage(seen: Seen): string[] {
  const where = `${seen.moment}, ${seen.tab}`;
  const out: string[] = [];
  if (seen.expect !== undefined && !seen.expect.test(seen.text)) {
    out.push(
      `${where}: expected ${String(seen.expect)}, the page says: ${seen.text.slice(0, 200)}`,
    );
  }
  const broken = seen.text.match(BROKEN)?.[0];
  if (broken !== undefined) out.push(`${where}: a broken value (${broken}) on the page`);
  for (const pattern of new Set([NO_SUCH_WEEK, NOT_THEN[seen.when ?? "season"]])) {
    const said = pattern && seen.text.match(pattern);
    if (said) {
      const around = seen.text.slice(Math.max(0, (said.index ?? 0) - 80), (said.index ?? 0) + 80);
      out.push(`${where}: "${said[0]}" at the wrong time of year: …${around}…`);
    }
  }
  if (seen.sidewaysPixels > 0) out.push(`${where}: scrolls sideways by ${seen.sidewaysPixels}px`);
  return out;
}

/** A response of our server that is a fault; a 409 is a planned answer. */
export function isFaultStatus(status: number): boolean {
  return status >= 400 && status !== 409;
}

/** What a known fault's page shows: still there (to report), or gone (fails the run). */
export function checkKnown(known: Known, text: string): { still?: string; fault?: string } {
  if (known.pattern.test(text))
    return { still: `${known.moment} (#${known.issue}): ${known.says}` };
  return { fault: `#${known.issue} looks fixed ("${known.says}"): remove its line from KNOWN` };
}

export function checkFixed(fixed: Known, text: string): string | undefined {
  return fixed.pattern.test(text) ? `#${fixed.issue} is back: ${fixed.says}` : undefined;
}
