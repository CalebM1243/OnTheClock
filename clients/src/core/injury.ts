/**
 * A player's injury status as a short tag beside his name, and what it has meant.
 * Shown only: no value, order or chance depends on it.
 */
export interface InjuryView {
  /** The tag: "IR", "PUP", "Out", "Doubtful", "Suspended", "Questionable". */
  readonly tag: string;
  /** The status in words, for a screen reader: "on injured reserve". */
  readonly words: string;
  /** The sentences shown on hover or tap. */
  readonly detail: string;
  /** A status that has cost almost nothing: shown quietly. */
  readonly quiet: boolean;
}

/** Games missed of 17 by players listed this way before week 1 (2016 to 2024). Only
 * the statuses that have cost much get a number. */
const RESERVE_MISSED = " Players listed like this before week 1 have missed about 13 of 17 games.";
const OUT_MISSED = " Players listed like this before week 1 have missed about 8 of 17 games.";

interface Known {
  readonly tag: string;
  readonly words: string;
  readonly said: string;
}

/** By the source's word, upper-cased. Any other status gets no tag. */
const KNOWN: ReadonlyMap<string, Known> = new Map([
  ["IR", { tag: "IR", words: "on injured reserve", said: `On injured reserve.${RESERVE_MISSED}` }],
  [
    "PUP",
    {
      tag: "PUP",
      words: "physically unable to perform",
      said: `On the physically unable to perform list.${RESERVE_MISSED}`,
    },
  ],
  ["OUT", { tag: "Out", words: "out", said: `Listed as out.${OUT_MISSED}` }],
  ["DOUBTFUL", { tag: "Doubtful", words: "doubtful", said: "Listed as doubtful." }],
  ["SUS", { tag: "Suspended", words: "suspended", said: "Suspended." }],
  ["QUESTIONABLE", { tag: "Questionable", words: "questionable", said: "Listed as questionable." }],
]);

/** "Status read Aug 30, 2:05 PM." in the person's own time, or nothing. */
function readWords(readAt: string | null | undefined): string {
  const time = typeof readAt === "string" ? new Date(readAt) : null;
  if (time === null || Number.isNaN(time.getTime())) return "";
  const when = time.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
  return ` Status read ${when}.`;
}

export function injuryView(
  status: string | null | undefined,
  readAt?: string | null,
): InjuryView | null {
  const known = KNOWN.get((status ?? "").trim().toUpperCase());
  if (known === undefined) return null;
  return {
    tag: known.tag,
    words: known.words,
    detail: `${known.said}${readWords(readAt)}`,
    quiet: known.tag === "Questionable",
  };
}

/** The tags of a board's players. The advice names them by our key
 * (`sleeper:<id>`), the odds by the bare id; either finds its player. */
export type InjuryLookup = (playerId: string) => InjuryView | null;

export function injuryLookup(
  served:
    | {
        readonly injuries?: Readonly<Partial<Record<string, string>>>;
        readonly projections: { readonly readAt?: string | null };
      }
    | null
    | undefined,
): InjuryLookup {
  const statuses = served?.injuries ?? {};
  const readAt = served?.projections.readAt;
  return (playerId) => injuryView(statuses[playerId] ?? statuses[`sleeper:${playerId}`], readAt);
}
