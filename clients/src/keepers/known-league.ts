/** The Sleeper league and username this browser already knows, so nobody types them twice. */
import { loadChoice, validUsername } from "../league/load";
import { saidAnyway, startsFresh } from "../site/league-kind";
import { leagueOnLeaguePage, SLEEPER_USER_KEY } from "../site/league-link";
import type { LeagueSetup } from "../site/league-setup";

interface Store {
  getItem(key: string): string | null;
}

export interface KnownLeague {
  readonly id: string;
  readonly user: string;
  readonly name: string | null;
}

/** The username to read `leagueId` with: the one the League page reads it with, else the
 * one typed on a prep page last, else the League page's own. "" when none is known. */
export function knownUser(store: Store, leagueId: string | null): string {
  try {
    const choice = loadChoice(store);
    if (choice !== null && choice.leagueId === leagueId) return choice.username;
    const typed = store.getItem(SLEEPER_USER_KEY)?.trim() ?? "";
    return validUsername(typed) ? typed : (choice?.username ?? "");
  } catch {
    // Blocked storage: nothing is known.
    return "";
  }
}

/** The league "Your league" names, or the League page's when it names none. `null` for an
 * ESPN league, no league, or no username to read it with. */
export function knownLeague(
  store: Store & { setItem(k: string, v: string): void },
  setup: LeagueSetup,
): KnownLeague | null {
  try {
    const source = setup.source.kind === "typed" ? leagueOnLeaguePage(store) : setup.source;
    if (source.kind !== "sleeper") return null;
    const user = knownUser(store, source.id);
    if (user === "") return null;
    const choice = loadChoice(store);
    const chosen = choice?.leagueId === source.id ? choice.name : undefined;
    return { id: source.id, user, name: source.name ?? chosen ?? null };
  } catch {
    return null;
  }
}

/** The league that keeps nobody, when the page should say so instead of asking:
 * Sleeper called it a redraft league and the person has not asked for the page all the same. */
export function keepsNobody(
  store: Store & { setItem(k: string, v: string): void },
  setup: LeagueSetup,
): { readonly id: string; readonly name: string } | null {
  try {
    const source = setup.source.kind === "typed" ? leagueOnLeaguePage(store) : setup.source;
    if (source.kind !== "sleeper") return null;
    const { id } = source;
    if (!startsFresh(store, id) || saidAnyway(store, id)) return null;
    const choice = loadChoice(store);
    const chosen = choice?.leagueId === id ? choice.name : undefined;
    return { id, name: source.name ?? chosen ?? "Your league" };
  } catch {
    return null;
  }
}
