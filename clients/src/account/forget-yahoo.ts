/**
 * After Yahoo is disconnected: this browser forgets the Yahoo league too, on every page
 * that names it. The privacy page promises that disconnecting deletes all of it. Other
 * leagues saved here stay, and the League page goes back to one of them.
 */
import type { TextStore } from "../dashboard/remembered";
import {
  ESPN_CHOICE_KEY,
  loadChoice,
  loadPlatform,
  PLATFORM_KEY,
  savePlatform,
  YAHOO_CHOICE_KEY,
  YAHOO_LEAGUE,
} from "../league/choice";
import { DRAFTS_KEY } from "../league/draft-note";
import { KIND_KEY } from "../league/kind";
import { countWithout } from "../league/league-count";
import { dropCarry, type CookieJar } from "../site/carry-cookie";
import { dropTabLeague } from "../site/saved-league";

type Store = TextStore & { removeItem(key: string): void };
type Fields = Record<string, unknown>;

const SETUP_KEY = "ontheclock.setup.v1";
const READY_KEY = "ontheclock.ready.v1";
const LAST_READ_KEY = "ontheclock.read.v1";

const isFields = (value: unknown): value is Fields => typeof value === "object" && value !== null;
const isYahoo = (key: unknown): boolean => typeof key === "string" && key.startsWith("yahoo:");

function fieldsIn(store: Store, key: string): Fields | null {
  try {
    const value: unknown = JSON.parse(store.getItem(key) ?? "null");
    return isFields(value) ? value : null;
  } catch {
    return null; // damaged: nothing in it can be read, by us or by a page
  }
}

/** "Your league" on the draft prep pages, when it is a Yahoo one. */
function forgetSetup(store: Store): void {
  const source = fieldsIn(store, SETUP_KEY)?.source;
  if (isFields(source) && source.kind === "yahoo") store.removeItem(SETUP_KEY);
}

/** And the preparations kept beside it for Yahoo leagues. */
function forgetSetups(store: Store): void {
  const kept = fieldsIn(store, "ontheclock.setups.v1");
  if (kept === null || !Array.isArray(kept.list)) return;
  const list = kept.list.filter((one) => !(isFields(one) && String(one.key).startsWith("yahoo ")));
  store.setItem("ontheclock.setups.v1", JSON.stringify({ ...kept, list }));
}

/** What the "Get ready" list kept for Yahoo leagues: dates, sheets and practice drafts. */
function forgetReady(store: Store): void {
  const ready = fieldsIn(store, READY_KEY);
  if (ready === null) return;
  const without = (map: unknown): unknown =>
    isFields(map)
      ? Object.fromEntries(Object.entries(map).filter(([k, v]) => !isYahoo(k) && !isYahoo(v)))
      : map;
  const left = Object.entries(ready).map(([name, map]) => [name, without(map)]);
  store.setItem(READY_KEY, JSON.stringify(Object.fromEntries(left)));
}

/** Yahoo's part of the drafts still to come, which every League page speaks of. */
function forgetDrafts(store: Store): void {
  const note = fieldsIn(store, DRAFTS_KEY);
  if (note === null || !Array.isArray(note.drafts)) return;
  const drafts = (note.drafts as unknown[]).filter((d) => !isFields(d) || d.platform !== "yahoo");
  store.setItem(DRAFTS_KEY, JSON.stringify({ ...note, drafts }));
}

/** Which Yahoo leagues are guillotine ones. */
function forgetKinds(store: Store): void {
  const kinds = fieldsIn(store, KIND_KEY);
  if (kinds === null) return;
  const left = Object.entries(kinds).filter(([league]) => !isYahoo(league));
  store.setItem(KIND_KEY, JSON.stringify(Object.fromEntries(left)));
}

/** Lines the League pages keep by league: the team picked for odds and for rivalries, the
 * chance last seen and what was marked done. Other leagues' lines stay. */
function forgetLines(store: Store): void {
  const keep = (key: string, stays: (name: string) => boolean): void => {
    const map = fieldsIn(store, key);
    if (map === null) return;
    if (Array.isArray(map)) {
      const left = map.filter((e) => !isFields(e) || e.platform !== "yahoo");
      store.setItem(key, JSON.stringify(left));
      return;
    }
    const left = Object.entries(map).filter(([name]) => stays(name));
    store.setItem(key, JSON.stringify(Object.fromEntries(left)));
  };
  const byId = (name: string): boolean => !YAHOO_LEAGUE.test(name);
  keep("ontheclock.league.odds-team.v1", byId);
  keep("ontheclock.league.rivalry-team.v1", byId);
  keep("ontheclock.league.chance.v1", (name) => !name.startsWith("yahoo|"));
  keep("ontheclock.league.done.v1", () => true);
  keep("ontheclock.league.claims.v1", () => true);
}

/** What the last read of a Yahoo league gave the draft prep pages (site/last-read.ts). */
function forgetReads(store: Store): void {
  const reads = fieldsIn(store, LAST_READ_KEY);
  if (reads === null) return;
  const left = Object.entries(reads).filter(([league]) => !isYahoo(league));
  store.setItem(LAST_READ_KEY, JSON.stringify(Object.fromEntries(left)));
}

/** The League page's site: the other league saved here, or none chosen yet. */
function leaveYahoo(store: Store): void {
  if (loadPlatform(store) !== "yahoo") return;
  if (loadChoice(store) !== null) savePlatform(store, "sleeper");
  else if (store.getItem(ESPN_CHOICE_KEY) !== null) savePlatform(store, "espn");
  else store.removeItem(PLATFORM_KEY);
}

/** Never throws: blocked storage had nothing to forget. */
export function forgetYahoo(
  store: () => Store = () => globalThis.localStorage,
  jar: CookieJar = document,
): void {
  try {
    const here = store();
    here.removeItem(YAHOO_CHOICE_KEY);
    here.removeItem("ontheclock.league.linked.v1"); // may name the Yahoo league
    countWithout(here, "yahoo");
    forgetSetup(here);
    forgetSetups(here);
    forgetReady(here);
    forgetReads(here);
    forgetDrafts(here);
    forgetKinds(here);
    forgetLines(here);
    leaveYahoo(here);
    dropCarry(jar);
    dropTabLeague();
  } catch {
    // Nothing was kept.
  }
}
