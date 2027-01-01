/**
 * A league opened from a link (an alert, a shared address) isn't the person's league until
 * it has answered once: what was chosen before is kept here, and put back if the linked one
 * turns out to be gone. No browser globals here.
 */
import type { TextStore } from "../dashboard/remembered";
import { writeLeagueToSetup } from "../site/league-link";
import { chooseLinked, type DeepLink } from "./deep-link";
import {
  ESPN_CHOICE_KEY,
  loadChoice,
  loadPlatform,
  PLATFORM_KEY,
  SLEEPER_CHOICE_KEY,
  type Platform,
} from "./load";

const LINKED_KEY = "ontheclock.league.linked.v1";
const KEYS = [PLATFORM_KEY, SLEEPER_CHOICE_KEY, ESPN_CHOICE_KEY] as const;

/** localStorage can also take a key away. */
export type LinkStore = TextStore & { removeItem?(key: string): void };

type Saved = readonly (string | null)[];

interface Pending {
  readonly platform: Platform;
  readonly leagueId: string | null;
  readonly before: Saved;
}

export interface Chosen {
  readonly platform: Platform;
  readonly leagueId: string;
  /** "" when this browser was never told it. */
  readonly name: string;
}

/** The league saved on the site last used, or null. */
export function chosenNow(store: Pick<TextStore, "getItem">): Chosen | null {
  const platform = loadPlatform(store);
  if (platform === "espn") {
    const leagueId = store.getItem(ESPN_CHOICE_KEY) ?? "";
    return leagueId === "" ? null : { platform, leagueId, name: "" };
  }
  const choice = loadChoice(store);
  return choice === null ? null : { platform, leagueId: choice.leagueId, name: choice.name ?? "" };
}

function readPending(store: Pick<TextStore, "getItem">): Pending | null {
  try {
    // Our own record: enough that it can't throw later.
    const raw = JSON.parse(store.getItem(LINKED_KEY) ?? "") as Pending | null;
    return Array.isArray(raw?.before) ? raw : null;
  } catch {
    return null;
  }
}

function put(store: LinkStore, key: string, value: string | null): void {
  try {
    if (value === null && store.removeItem !== undefined) store.removeItem(key);
    else store.setItem(key, value ?? "");
  } catch {
    // Full or blocked storage: not kept, and the page goes on.
  }
}

/** The person chose a league themselves, or the linked one answered: nothing to go back to. */
export function forgetLinked(store: LinkStore): void {
  if (readPending(store) !== null) put(store, LINKED_KEY, null);
}

/** Open a linked league. The page reads it as the chosen one; "Your league" (the draft
 * pages' record) hears of it only once it has answered. */
export function followLink(store: LinkStore, link: DeepLink): void {
  if (link.platform === null) return;
  const before = readPending(store)?.before ?? KEYS.map((key) => store.getItem(key));
  const was = chosenNow(store);
  // A link naming no league only changes the site.
  const noLeague = link.leagueId === null;
  const same = was?.platform === link.platform && was.leagueId === link.leagueId;
  if (!noLeague && !same) {
    const pending: Pending = { platform: link.platform, leagueId: link.leagueId, before };
    put(store, LINKED_KEY, JSON.stringify(pending));
  }
  try {
    chooseLinked(store, link);
  } catch {
    return; // Full or blocked storage: the page opens on the league it has.
  }
  // A second tap before the league has answered says no more than the first did.
  const now = chosenNow(store);
  if (now === null || !neverAnswered(store, now.platform, now.leagueId)) writeLeagueToSetup(store);
}

/** A good answer for a league: a linked one is now the person's own. */
export function linkAnswered(store: LinkStore, platform: Platform, leagueId: string): void {
  const pending = readPending(store);
  if (pending?.platform !== platform || pending.leagueId !== leagueId) return;
  forgetLinked(store);
  writeLeagueToSetup(store);
}

/** Put back what was chosen before the link that named this league (null: no link did).
 * Returns the league now saved, which may be none, and how to try the linked one again. */
export function undoLink(
  store: LinkStore,
  platform: Platform,
  leagueId: string | null,
): { readonly back: Chosen | null; readonly redo: () => void } | null {
  const pending = readPending(store);
  if (pending?.platform !== platform || pending.leagueId !== leagueId) return null;
  const linked = KEYS.map((key) => store.getItem(key));
  const restore = (saved: Saved): void =>
    KEYS.forEach((key, i) => put(store, key, saved[i] ?? null));
  restore(pending.before);
  forgetLinked(store);
  const redo = (): void => {
    put(store, LINKED_KEY, JSON.stringify(pending));
    restore(linked);
  };
  return { back: chosenNow(store), redo };
}

/** Whether this league came from a link and has never answered. */
export function neverAnswered(
  store: Pick<TextStore, "getItem">,
  platform: Platform,
  leagueId: string,
): boolean {
  const pending = readPending(store);
  return pending?.platform === platform && pending.leagueId === leagueId;
}
