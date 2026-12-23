/**
 * The League page keeps its own league choice (the platform, a Sleeper league with a
 * username, an ESPN league). "Your league" (league-setup.ts) is the one record every draft
 * prep page reads, so the two are kept in step: a choice made on the League page is
 * written into the record, and a league set in the record is what the League page opens
 * with.
 */
import {
  ESPN_CHOICE_KEY,
  loadChoice,
  loadPlatform,
  saveChoice,
  savePlatform,
  type LeagueChoice,
  type Platform,
} from "../league/load";
import { loadSetup, saveSetup, type LeagueSetup, type Source } from "./league-setup";

interface Store {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

/** The Sleeper username the keepers page and the bar remember. */
export const SLEEPER_USER_KEY = "ontheclock.keepers.sleeperUser.v1";

function attempt(run: () => void): void {
  try {
    run();
  } catch {
    // Blocked storage: nothing is kept, nothing breaks.
  }
}

/** The league the League page has chosen now, as a source (typed when there is none). */
export function leagueOnLeaguePage(store: Store): Source {
  const platform = loadPlatform(store);
  if (platform === "sleeper") {
    const choice = loadChoice(store);
    return choice === null ? { kind: "typed" } : { kind: "sleeper", id: choice.leagueId };
  }
  const id = store.getItem(ESPN_CHOICE_KEY);
  return id !== null && /^\d{1,20}$/.test(id) ? { kind: "espn", id } : { kind: "typed" };
}

/** After a choice on the League page: the record names that league too. */
export function writeLeagueToSetup(store: Store): void {
  attempt(() => {
    const source = leagueOnLeaguePage(store);
    if (source.kind === "typed") return;
    saveSetup(store, { ...loadSetup(store), source });
  });
}

/** A platform picked on the League page: kept there and in "Your league". */
export function rememberPlatform(store: Store, platform: Platform): void {
  savePlatform(store, platform);
  writeLeagueToSetup(store);
}

/** A Sleeper league chosen on the League page: kept there and in "Your league". */
export function rememberSleeper(store: Store, choice: LeagueChoice): void {
  saveChoice(store, choice);
  writeLeagueToSetup(store);
}

/** An ESPN league chosen on the League page: kept there and in "Your league". */
export function rememberEspn(store: Store, leagueId: string): void {
  store.setItem(ESPN_CHOICE_KEY, leagueId);
  writeLeagueToSetup(store);
}

/** The record, with the League page's league in it when the record names none. */
export function loadSetupWithLeague(store: Store): LeagueSetup {
  const setup = loadSetup(store);
  if (setup.source.kind !== "typed") return setup;
  const source = leagueOnLeaguePage(store);
  if (source.kind === "typed") return setup;
  const next = { ...setup, source };
  attempt(() => saveSetup(store, next));
  return next;
}

/** Before the League page reads its choice: the league in the record is the chosen one. */
export function adoptLeagueFromSetup(store: Store): void {
  attempt(() => {
    const { source } = loadSetupWithLeague(store);
    if (source.kind === "espn") {
      savePlatform(store, "espn");
      store.setItem(ESPN_CHOICE_KEY, source.id);
    } else if (source.kind === "sleeper") {
      const known = loadChoice(store);
      const username = known?.username ?? store.getItem(SLEEPER_USER_KEY)?.trim() ?? "";
      if (known?.leagueId === source.id) {
        savePlatform(store, "sleeper");
      } else if (/^[A-Za-z0-9_]{1,40}$/.test(username)) {
        saveChoice(store, { leagueId: source.id, username });
        savePlatform(store, "sleeper");
      }
    }
  });
}
