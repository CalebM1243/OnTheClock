/** The short tag for a player's injury status, for every place that shows one. */
export interface StatusWords {
  /** The tag: "IR", "PUP", "Out", "Doubtful", "Suspended", "Questionable". */
  readonly tag: string;
  /** The status in words, for a screen reader: "on injured reserve". */
  readonly words: string;
  /** A status that has cost almost nothing: shown quietly. */
  readonly quiet: boolean;
}

/** Tag and words by the source's word, upper-cased. */
const KNOWN: Readonly<Record<string, readonly [tag: string, words: string]>> = {
  IR: ["IR", "on injured reserve"],
  PUP: ["PUP", "physically unable to perform"],
  OUT: ["Out", "out"],
  DOUBTFUL: ["Doubtful", "doubtful"],
  SUS: ["Suspended", "suspended"],
  QUESTIONABLE: ["Questionable", "questionable"],
};

/** Null for a status we have no words for. */
export function statusWords(status: string | null | undefined): StatusWords | null {
  const key = (status ?? "").trim().toUpperCase();
  const known = Object.hasOwn(KNOWN, key) ? KNOWN[key] : undefined;
  if (known === undefined) return null;
  const [tag, words] = known;
  return { tag, words, quiet: tag === "Questionable" };
}
