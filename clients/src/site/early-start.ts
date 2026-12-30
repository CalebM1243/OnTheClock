/**
 * The first script of every page with an app (scripts/early-start-plugin.mjs puts it there,
 * `async`): a few kilobytes that ask the server for what this page shows first, while the
 * page's own code, thirty times its size, is still on its way. The page then takes those
 * answers over (core/early.ts). It draws nothing and changes nothing: without it, or when it
 * guesses wrong, the page asks for itself as before.
 */
import { askEarly, askGuess, lastBoardPath } from "../core/early";
import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { ESPN_CHOICE_KEY, loadChoice, loadPlatform } from "../league/choice";
import { parseDeepLink } from "../league/deep-link";
import { advicePath, ESPN_LEAGUES, formatPath, lineupPath } from "../league/paths";
import { browserTabHistory } from "../league/tab-history";
import { wasSignedIn } from "./signed-in-note";

/** Which first answers each League tab shows. The other tabs ask for their own. */
const TABS: Readonly<Record<string, readonly (typeof lineupPath)[]>> = {
  week: [lineupPath, advicePath],
  lineup: [lineupPath],
  waivers: [advicePath],
};

/** The league to ask for: the one in the link, else the one chosen on this device. A Yahoo
 * league is read by the page itself: nothing of a Sleeper one is asked for it. */
function sleeperChoice(platform: string, link: ReturnType<typeof parseDeepLink>, store: TextStore) {
  if (platform !== "sleeper") return null;
  if (link !== null && link.leagueId !== null && link.username !== null)
    return { leagueId: link.leagueId, username: link.username };
  return loadChoice(store);
}

/** The page of all leagues, where a visit opens for someone in several (theme-init.js). */
const ALL_LEAGUES = "leagues";

function leaguePaths(store: TextStore, hash: string, savedTab: string | null): string[] {
  const link = parseDeepLink(hash);
  if (link === null && savedTab === ALL_LEAGUES) return [ESPN_LEAGUES];
  const reads = TABS[link?.tab ?? savedTab ?? "week"] ?? [];
  const platform = link?.platform ?? loadPlatform(store);
  if (platform === "espn") {
    const leagueId = link?.leagueId ?? store.getItem(ESPN_CHOICE_KEY);
    // Which league it is comes from the list, so a wrong guess here costs one short answer.
    const known = leagueId !== null && /^\d{1,20}$/.test(leagueId);
    return [ESPN_LEAGUES, ...(known ? reads.map((path) => path("espn", leagueId, null)) : [])];
  }
  const choice = sleeperChoice(platform, link, store);
  if (choice === null) return [];
  const { leagueId, username } = choice;
  return [formatPath(leagueId), ...reads.map((path) => path("sleeper", leagueId, username))];
}

/** The part of the League page each of its main tabs is in. A page under More is named by
 * its tab, and the build knows its script (scripts/early-start-plugin.mjs). */
const TAB_PARTS: Readonly<Record<string, string>> = {
  week: "ThisWeek",
  lineup: "Lineup",
  waivers: "Waivers",
  trade: "TradeAnalyzer",
  [ALL_LEAGUES]: "AllLeagues",
};

/** The part a page opens on, when it opens on one: its code can be on its way with the page's
 * own, instead of after it. The Draft page opens on the panel when its address names a draft. */
export function openingPart(
  pathname: string,
  search: string,
  hash: string,
  savedTab: string | null,
): string | null {
  if (!pathname.startsWith("/app/league/")) return /[?&]draft=./.test(search) ? "live-part" : null;
  const tab = parseDeepLink(hash)?.tab ?? savedTab ?? "week";
  return TAB_PARTS[tab] ?? tab;
}

/** On the League page with no league chosen the start page stands in the tab's place. */
const startsOver = (store: TextStore, hash: string, part: string | null): boolean =>
  part === TAB_PARTS.week &&
  loadPlatform(store) !== "yahoo" &&
  forLeague("{league}/", store, hash) === null;

/** Asks for the part's files, named on this script's own tag by the build. */
function askForPart(page: Window, part: string | null): void {
  const tag = page.document.querySelector<HTMLScriptElement>("script[data-parts]");
  if (tag === null || part === null) return;
  const { parts, names = "", from = "" } = tag.dataset;
  const files = names.split(" ");
  for (const place of (JSON.parse(parts ?? "{}") as Record<string, readonly number[]>)[part] ??
    []) {
    const link = page.document.createElement("link");
    link.rel = "modulepreload";
    link.crossOrigin = "";
    link.href = `${from}${files[place] ?? ""}.js`;
    page.document.head.append(link);
  }
}

/** What the page's own file says it asks for first (`early` in its page.json, or in the file of
 * the page under More that opens), named on this script's own tag by the build. */
function toldToAsk(page: Window, tab: string | null): readonly string[] {
  const told = page.document.querySelector<HTMLScriptElement>("script[data-asks]")?.dataset.asks;
  const asks = JSON.parse(told ?? "[]") as readonly string[] | Record<string, readonly string[]>;
  return Array.isArray(asks)
    ? (asks as readonly string[])
    : ((asks as Record<string, readonly string[]>)[tab ?? ""] ?? []);
}

/** One of them for the league of this visit: `{league}` its address, `{user}` whose it is as
 * the whole query, `{mine}` the same before the rest of one. `null` without a league. */
export function forLeague(ask: string, store: TextStore, hash = ""): string | null {
  if (!ask.startsWith("{league}/")) return ask;
  const link = parseDeepLink(hash);
  const platform = link?.platform ?? loadPlatform(store);
  const espn = platform === "espn" ? (link?.leagueId ?? store.getItem(ESPN_CHOICE_KEY)) : null;
  const choice = sleeperChoice(platform, link, store);
  const id = choice?.leagueId ?? espn;
  if (id === null || !/^\d{1,20}$/.test(id)) return null;
  const user = choice === null ? "" : `user=${encodeURIComponent(choice.username)}`;
  return ask
    .replace("{league}", `/api/v1/${platform}/leagues/${id}`)
    .replace("{user}", user === "" ? "" : `?${user}`)
    .replace("{mine}", user === "" ? "" : `${user}&`);
}

/** What the page at `pathname` asks for first. */
export function firstPaths(
  pathname: string,
  store: TextStore,
  hash = "",
  savedTab: string | null = null,
): string[] {
  switch (/^\/app\/([a-z]*)/.exec(pathname)?.[1]) {
    case "league":
      return leaguePaths(store, hash, savedTab);
    case "account":
      return ["/api/v1/account", "/api/v1/imports", "/api/v1/alerts"];
    case "stats":
      return ["/api/v1/stats"];
    case "strategies":
      return ["/api/v1/strategies"];
    case "board": {
      // The list as it was shown last time; a league whose shape changed asks for its own.
      const last = lastBoardPath(store);
      return last === null ? [] : [last];
    }
    default:
      return [];
  }
}

export function startEarly(page: Window & typeof globalThis): void {
  try {
    const store = page.localStorage;
    const { origin, pathname, search, hash } = page.location;
    const { token } = loadRemembered(store);
    // Every page asks who is signed in (by the cookie, never the key); signed out, that is all.
    askEarly(origin, "", "/auth/me");
    if (token === "" && !wasSignedIn(store)) return;
    const savedTab =
      browserTabHistory(page).current() ?? page.document.documentElement.dataset.tab ?? null;
    for (const path of firstPaths(pathname, store, hash, savedTab)) askEarly(origin, token, path);
    for (const ask of toldToAsk(page, parseDeepLink(hash)?.tab ?? savedTab)) {
      const path = forLeague(ask, store, hash);
      if (path === null) continue;
      if (path === ask) askGuess(origin, token, path, store);
      else askEarly(origin, token, path);
    }
    const part = openingPart(pathname, search, hash, savedTab);
    askForPart(page, startsOver(store, hash, part) ? "StartPage" : part);
  } catch {
    // Blocked storage: the page asks for itself.
  }
}

/** How long a page has been still before the next pages are fetched. */
export const QUIET_MS = 3000;

/** The places of the bottom bar, This week and the draft page first: each one's address under
 * the built folder and its name in `next.json` (scripts/early-start-plugin.mjs). */
export const NEXT: readonly (readonly [address: string, name: string])[] = [
  ["league/", "league"],
  ["", "main"],
  ["board/", "board"],
  ["today/", "today"],
  ["account/", "account"],
];

/** How many code files the fetch ahead asks for at a time. */
export const LANES = 4;

interface Connection {
  readonly saveData?: boolean;
  readonly effectiveType?: string;
}

/** Whether the line can carry what may not be needed: not when the device asks to save data
 * or the signal is weak. A browser that doesn't say (Safari) is taken to have room. */
export function hasRoom(connection: Connection | undefined): boolean {
  return connection?.saveData !== true && !/2g|3g/.test(connection?.effectiveType ?? "");
}

/**
 * Fetches the bar's other pages into the browser's own store, so a tap on the bar waits only
 * for the league's numbers: first each page itself (a few kilobytes; the server lets a browser
 * keep one for five minutes, api/web.py), then their code, `LANES` files at a time: one at a
 * time took 13 s on a slow phone, and a tap in that time waited for what was not here yet.
 * Once the page is up and has been still for a moment, at the lowest priority, and nothing
 * more is asked for after a file that could not be had. The code keeps for a year
 * and a page still fresh is not asked for again, so a second visit fetches next to nothing.
 * `app`: the address of the built pages' folder; `here`: the page this one is.
 */
export async function fetchNext(app: string, get: typeof fetch = fetch, here = ""): Promise<void> {
  try {
    const answer = await get(`${app}next.json`, { priority: "low" });
    if (!answer.ok) return;
    const pages = (await answer.json()) as Record<string, readonly string[]>;
    for (const [address] of NEXT) {
      if (`${app}${address}` === here) continue;
      const page = await get(`${app}${address}`, { priority: "low" });
      await page.arrayBuffer();
    }
    const files = [...new Set(NEXT.flatMap(([, name]) => pages[name] ?? []))];
    const lane = async (): Promise<void> => {
      try {
        for (let file = files.shift(); file !== undefined; file = files.shift()) {
          const got = await get(`${app}${file}`, { priority: "low", cache: "force-cache" });
          await got.arrayBuffer();
        }
      } catch (error) {
        files.length = 0;
        throw error;
      }
    };
    await Promise.all(Array.from({ length: LANES }, lane));
  } catch {
    // Offline, or a new version was put up meanwhile: the next page fetches its own.
  }
}

/** Calls `then` once the page has loaded and a few seconds have passed. */
function whenQuiet(page: Window, then: () => void): void {
  const wait = (): void => void page.setTimeout(then, QUIET_MS);
  if (page.document.readyState === "complete") wait();
  else page.addEventListener("load", wait, { once: true });
}

/** Only for someone with a league here, never while a draft may be running: on the draft page
 * and in practice the advice has the line to itself. */
export function prepareNext(page: Window & typeof globalThis): void {
  const { connection } = page.navigator as { connection?: Connection };
  const known = page.document.documentElement.hasAttribute("data-known");
  const drafting = /^\/app\/(index\.html)?$/.test(page.location.pathname);
  if (!known || !hasRoom(connection)) return;
  if (drafting && loadRemembered(page.localStorage).draftId !== null) return;
  if (page.location.pathname.startsWith("/app/practice/")) return;
  whenQuiet(page, () => void fetchNext("/app/", fetch, page.location.pathname));
}

if (typeof window !== "undefined" && window.location.pathname.startsWith("/app/")) {
  startEarly(window);
  try {
    prepareNext(window);
  } catch {
    // Blocked storage: the next page fetches its own code.
  }
}
