/**
 * The League page keeps its own league choice (the platform, a Sleeper league with a
 * username, an ESPN league). "Your league" (league-setup.ts) is the one record every draft
 * prep page reads. The two are kept in step by passing a choice on when it is made, never
 * on opening a page, so the newest choice wins wherever it was made:
 *
 * - a league chosen on the League page (or by a tapped alert) is written into the record,
 *   which then names that league but says its settings were not read from it;
 * - a league filled in on a prep page (the bar, "Read my keepers") is written to the
 *   League page's choice.
 */
import {
  ESPN_CHOICE_KEY,
  loadChoice,
  loadPlatform,
  saveChoice,
  loadYahooChoice,
  saveYahooChoice,
  savePlatform,
  type LeagueChoice,
  type Platform,
} from "../league/load";
import {
  cleanSetup,
  hasSavedLeague,
  loadSetup,
  saveSetup,
  type LeagueSetup,
  type Source,
} from "./league-setup";
import { chooseTyped, keptSetup, setupKey, typedChosen } from "./setups";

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

/** The Sleeper username this browser was told, on the League page or a prep page, or null. */
export function sleeperUserOf(store: Pick<Store, "getItem">): string | null {
  try {
    const user = loadChoice(store)?.username ?? store.getItem(SLEEPER_USER_KEY) ?? "";
    return user.trim() === "" ? null : user.trim();
  } catch {
    return null;
  }
}

export const sameSource = (a: Source, b: Source): boolean =>
  a.kind === b.kind && (a.kind === "typed" || (b.kind !== "typed" && a.id === b.id));

/** The league the League page has chosen now, as a source (typed when there is none). */
export function leagueOnLeaguePage(store: Store): Source {
  const platform = loadPlatform(store);
  if (platform === "sleeper") {
    const choice = loadChoice(store);
    if (choice === null) return { kind: "typed" };
    const { leagueId: id, name } = choice;
    return name === undefined ? { kind: "sleeper", id } : { kind: "sleeper", id, name };
  }
  if (platform === "yahoo") {
    const choice = loadYahooChoice(store);
    if (choice === null) return { kind: "typed" };
    const { leagueId: id, name } = choice;
    return name === undefined ? { kind: "yahoo", id } : { kind: "yahoo", id, name };
  }
  const id = store.getItem(ESPN_CHOICE_KEY);
  return id !== null && /^\d{1,20}$/.test(id) ? { kind: "espn", id } : { kind: "typed" };
}

/** The setup naming `source`: what was kept for that league, or else the record's with
 * settings that were not read from it, and the bar says so. */
export function namingLeague(store: Store, setup: LeagueSetup, source: Source): LeagueSetup {
  if (sameSource(setup.source, source)) return setup;
  const kept = keptSetup(store, setupKey(source));
  if (kept !== undefined) {
    const theirs = cleanSetup(kept.setup);
    // The newer name, where this choice carries one.
    return "name" in source ? { ...theirs, source } : theirs;
  }
  // The old league's draft spot, order and defender spots say nothing about this one.
  return { ...setup, source, settingsRead: false, slot: 0, linear: false, defenders: 0 };
}

/** After a choice on the League page: the record names that league too. */
export function writeLeagueToSetup(store: Store): void {
  attempt(() => {
    const source = leagueOnLeaguePage(store);
    if (source.kind === "typed") return;
    const setup = loadSetup(store);
    const next = namingLeague(store, setup, source);
    if (next !== setup) saveSetup(store, next);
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

/** The record for a page that opens with no league named in it: the League page's league
 * stands in (this visit only: nothing is saved by opening a page), its settings unread. */
export function loadSetupWithLeague(store: Store): LeagueSetup {
  const setup = loadSetup(store);
  if (setup.source.kind !== "typed" || typedChosen(store)) return setup;
  const source = leagueOnLeaguePage(store);
  return source.kind === "typed" ? setup : namingLeague(store, setup, source);
}

/** A Yahoo league for the League page. The one already chosen there keeps its name. */
function sendYahoo(store: Store, leagueId: string, named: string | undefined): void {
  const known = loadYahooChoice(store);
  const name = named ?? (known?.leagueId === leagueId ? known.name : undefined) ?? "";
  saveYahooChoice(store, { leagueId, name });
  savePlatform(store, "yahoo");
}

/** After a league was filled in on a prep page: it is the League page's league too. */
export function sendLeagueToLeaguePage(store: Store): void {
  attempt(() => {
    const { source } = loadSetup(store);
    if (source.kind === "espn") {
      savePlatform(store, "espn");
      store.setItem(ESPN_CHOICE_KEY, source.id);
    } else if (source.kind === "yahoo") {
      sendYahoo(store, source.id, source.name);
    } else if (source.kind === "sleeper") {
      const known = loadChoice(store);
      // A league other than the known one was just filled in with the name typed then.
      const typed = store.getItem(SLEEPER_USER_KEY)?.trim() ?? "";
      const username = /^[A-Za-z0-9_]{1,40}$/.test(typed) ? typed : (known?.username ?? "");
      if (known?.leagueId === source.id) {
        savePlatform(store, "sleeper");
      } else if (/^[A-Za-z0-9_]{1,40}$/.test(username)) {
        saveChoice(store, { leagueId: source.id, username });
        savePlatform(store, "sleeper");
      }
    }
  });
}

/** Yahoo's name for the chosen league, which a second device is not told by the account: kept
 * in this browser only, and in "Your league" where that names the same league. */
export function nameYahoo(store: Store, leagueId: string, name: string): void {
  attempt(() => {
    const known = loadYahooChoice(store);
    if (known?.leagueId !== leagueId || known.name === name) return;
    saveYahooChoice(store, { leagueId, name });
    const setup = loadSetup(store);
    const { source } = setup;
    if (source.kind === "yahoo" && source.id === leagueId)
      saveSetup(store, { ...setup, source: { ...source, name } });
  });
}

/** A Yahoo league chosen on the League page: kept there and in "Your league". */
export function rememberYahoo(
  store: Store,
  league: { readonly leagueId: string; readonly name: string },
): void {
  saveYahooChoice(store, league);
  writeLeagueToSetup(store);
}

/** Goes over to `source`, everywhere: its own preparation, and the League page's league.
 * Gives back the setup now in use. */
export function chooseLeague(store: Store, source: Source): LeagueSetup {
  const setup = loadSetup(store);
  const typed = source.kind === "typed";
  const next = typed
    ? cleanSetup(keptSetup(store, "typed")?.setup ?? { ...setup, source })
    : namingLeague(store, setup, source);
  saveSetup(store, next);
  chooseTyped(store, typed);
  if (!typed) sendLeagueToLeaguePage(store);
  return next;
}

/** A page opened by a link that names a league (`?league=`, `?espn=`): the site goes over to
 * it, so the page and the ones beside it show the same one. Only for a browser that already
 * has a league: a first visit by someone's link saves nothing. */
export function followLink(store: Store, league: string | null, espn: string | null): void {
  attempt(() => {
    const source: Source | null =
      league !== null && /^\d{1,25}$/.test(league)
        ? { kind: "sleeper", id: league }
        : espn !== null && /^\d{1,20}$/.test(espn)
          ? { kind: "espn", id: espn }
          : null;
    if (source === null) return;
    if (!hasSavedLeague(store) && leagueOnLeaguePage(store).kind === "typed") return;
    chooseLeague(store, source);
  });
}
