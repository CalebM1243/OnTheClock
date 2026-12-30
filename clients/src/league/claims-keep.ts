/**
 * The claim list kept on this device (issue #3123), by account, league and week, as the done
 * marks are (marked-done.ts). It is gone when the week turns. No browser globals here.
 */
import type { TextStore } from "../dashboard/remembered";
import type { ClaimLine } from "./claims-model";
import type { Whose } from "./marked-done";

export const CLAIMS_KEY = "ontheclock.league.claims.v1";
/** The most lists kept, the newest of them. */
const KEPT = 20;

export interface Saved {
  readonly lines: readonly ClaimLine[];
  /** Lines ticked as typed into the site. */
  readonly typed: readonly string[];
}

interface Entry extends Saved {
  readonly who: string;
  readonly platform: string;
  readonly league: string;
  readonly week: number;
}

function looksLikeLine(value: unknown): value is ClaimLine {
  if (typeof value !== "object" || value === null) return false;
  const l = value as Record<string, unknown>;
  return typeof l.id === "string" && typeof l.name === "string";
}

function entries(store: TextStore): Entry[] {
  try {
    const all: unknown = JSON.parse(store.getItem(CLAIMS_KEY) ?? "[]");
    return Array.isArray(all)
      ? all.filter((e): e is Entry => Array.isArray((e as Entry | null)?.lines))
      : [];
  } catch {
    return [];
  }
}

const same = (e: Entry, whose: Whose): boolean =>
  e.who === whose.who && e.platform === whose.platform && e.league === whose.leagueId;

/** This week's list, `null` when none was saved. Without an account nothing is kept. */
export function keptClaims(whose: Whose, week: number): Saved | null {
  if (whose.who === null) return null;
  const found = entries(whose.storage).find((e) => same(e, whose) && e.week === week);
  if (found === undefined) return null;
  return {
    lines: found.lines.filter(looksLikeLine),
    typed: Array.isArray(found.typed) ? found.typed : [],
  };
}

/** `null` clears the list. Storage that is full or blocked keeps nothing. */
export function keepClaims(whose: Whose, week: number, saved: Saved | null): void {
  const { who, platform, leagueId } = whose;
  if (who === null) return;
  const others = entries(whose.storage).filter((e) => !same(e, whose));
  const mine = saved === null ? [] : [{ ...saved, who, platform, league: leagueId, week }];
  try {
    whose.storage.setItem(CLAIMS_KEY, JSON.stringify([...others, ...mine].slice(-KEPT)));
  } catch {
    // The list still stands on the open page.
  }
}
