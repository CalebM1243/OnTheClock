/** The Sleeper league and username this browser already knows, so nobody types them twice. */
import { chosenLeague, loadChoice, validUsername } from "../league/load";
import { espnKindKey, isDynasty, saidAnyway, startsFresh } from "../site/league-kind";
import { leagueOnLeaguePage, SLEEPER_USER_KEY } from "../site/league-link";
import type { LeagueSetup } from "../site/league-setup";

interface Store {
  getItem(key: string): string | null;
}

export interface KnownLeague {
  readonly site: "sleeper" | "yahoo";
  readonly id: string;
  readonly user: string;
  readonly name: string | null;
}

/** Whether the league the page is about is an ESPN one. */
export function onEspn(
  store: Store & { setItem(k: string, v: string): void },
  setup: LeagueSetup,
): boolean {
  try {
    const source = setup.source.kind === "typed" ? leagueOnLeaguePage(store) : setup.source;
    return source.kind === "espn";
  } catch {
    return false;
  }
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
 * ESPN league, no league, or a Sleeper league with no username to read it with (a Yahoo
 * league needs none). */
export function knownLeague(
  store: Store & { setItem(k: string, v: string): void },
  setup: LeagueSetup,
): KnownLeague | null {
  try {
    const source = setup.source.kind === "typed" ? leagueOnLeaguePage(store) : setup.source;
    if (source.kind === "yahoo") {
      const chosen = chosenLeague(store, "yahoo");
      const named = chosen?.leagueId === source.id ? chosen.name : undefined;
      return { site: "yahoo", id: source.id, user: "", name: source.name ?? named ?? null };
    }
    if (source.kind !== "sleeper") return null;
    const user = knownUser(store, source.id);
    if (user === "") return null;
    const choice = loadChoice(store);
    const chosen = choice?.leagueId === source.id ? choice.name : undefined;
    return { site: "sleeper", id: source.id, user, name: source.name ?? chosen ?? null };
  } catch {
    return null;
  }
}

/** The league with no keepers to choose, when the page should say so instead of asking: its site
 * called it a redraft league (nobody stays) or Sleeper a dynasty one (everyone does), and the
 * person has not asked for the page all the same. */
export function keepsNobody(
  store: Store & { setItem(k: string, v: string): void },
  setup: LeagueSetup,
): { readonly id: string; readonly name: string; readonly dynasty: boolean } | null {
  try {
    const source = setup.source.kind === "typed" ? leagueOnLeaguePage(store) : setup.source;
    if (source.kind !== "sleeper" && source.kind !== "espn") return null;
    const key = source.kind === "espn" ? espnKindKey(source.id) : source.id;
    const dynasty = isDynasty(store, key);
    if ((!dynasty && !startsFresh(store, key)) || saidAnyway(store, key)) return null;
    const choice = loadChoice(store);
    const chosen =
      source.kind === "sleeper" && choice?.leagueId === source.id ? choice.name : undefined;
    return { id: key, name: source.name ?? chosen ?? "Your league", dynasty };
  } catch {
    return null;
  }
}
