import { statusWords, type StatusWords } from "./injury-status";

/**
 * A player's injury status as a short tag beside his name, and what it has meant.
 * Shown only: no value, order or chance depends on it.
 */
export interface InjuryView extends StatusWords {
  /** The sentences shown on hover or tap. */
  readonly detail: string;
}

/** Games missed of 17 by players listed this way before week 1 (2016 to 2024). Only
 * the statuses that have cost much get a number. */
const RESERVE_MISSED = " Players listed like this before week 1 have missed about 13 of 17 games.";
const OUT_MISSED = " Players listed like this before week 1 have missed about 8 of 17 games.";

/** What each status has meant, by its tag. */
const SAID: Readonly<Record<string, string>> = {
  IR: `On injured reserve.${RESERVE_MISSED}`,
  PUP: `On the physically unable to perform list.${RESERVE_MISSED}`,
  Out: `Listed as out.${OUT_MISSED}`,
};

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
  const known = statusWords(status);
  if (known === null) return null;
  const { tag, words, quiet } = known;
  const said = SAID[tag] ?? (tag === "Suspended" ? "Suspended." : `Listed as ${words}.`);
  return { tag, words, detail: `${said}${readWords(readAt)}`, quiet };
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
