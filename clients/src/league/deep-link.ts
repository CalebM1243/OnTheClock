/**
 * The address a tapped alert opens: `/app/league/#leagues`, or `#lineup` (or `#waivers`,
 * `#trade`, `#week-recap`), with the
 * league as `#lineup/sleeper/{league}/{username}` or `#lineup/espn/{league}`. Site search adds
 * `#player/{name}`: Waivers, looking that player up. It is after the `#`,
 * so no league, username or name reaches a server's request log. `#nfl-games/{week}/{home}`
 * opens that NFL game, and `#waivers/p/{id}` a player on that tab. No browser globals here.
 */
import { isPlayerId } from "../player/address";
import {
  ESPN_CHOICE_KEY,
  saveChoice,
  savePlatform,
  validUsername,
  leagueIdFromInput,
  loadChoice,
  loadYahooChoice,
  saveYahooChoice,
  YAHOO_LEAGUE,
} from "./choice";
import { MORE } from "./more-meta";

/** The tabs an address may name: the four that stay on screen, "Your leagues", and the
 * pages under More that every league has (site search opens those, site/jump-list.ts). */
const MORE_LINKED = [
  "nfl",
  "allowed",
  "hurt",
  "players",
  "rosters",
  "standings",
  "weeks",
  "weekly",
  "odds",
  "power",
  "rules",
  "luck",
  "injuries",
  "rivalries",
  "history",
  "records",
  "claims",
  "built",
  "awards",
  "prizes",
  "story",
  "moves",
  "whatif",
  "regret",
  "recap",
  "stars",
  "managers",
  "draft",
  "compare",
] as const;
const LINKED_TABS: ReadonlySet<string> = new Set([
  "week",
  "lineup",
  "waivers",
  "trade",
  "leagues",
  "your-players",
  ...MORE_LINKED.map((page) => MORE[page].id),
]);

export interface DeepLink {
  /** "leagues" is "Your leagues" (LEAGUES_ID): an alert about several of them. */
  readonly tab: string;
  readonly platform: "sleeper" | "espn" | "yahoo" | null;
  readonly leagueId: string | null;
  readonly username: string | null;
  /** A player to open on that tab (`#{tab}/p/{id}`, player/address.ts). */
  readonly player?: string;
  /** A player's name to look up on that tab (`#player/{name}`). */
  readonly find?: string;
  /** The colored draft board, opened (`#draft/board`). */
  readonly board?: true;
  /** One NFL game to open (`#nfl-games/{week}/{home}`). */
  readonly game?: { readonly week: number; readonly home: string };
  /** This week's preview is to be opened (`#preview`). */
  readonly preview?: boolean;
}

/** As long as a name the look-up card takes. */
const NAME_MOST = 80;

/** The name in `#player/{name}`; null when it isn't one. */
function nameIn(part: string | undefined): string | null {
  try {
    const name = decodeURIComponent(part ?? "").trim();
    return name === "" || name.length > NAME_MOST ? null : name;
  } catch {
    return null; // a stray % sign
  }
}

/** What a league number looks like where the address carries nothing else. */
const NUMBERED = { espn: /^\d{1,20}$/, yahoo: YAHOO_LEAGUE } as const;

/** "#draft" opens the tab; "#draft/board" its colored board too. */
function tabAlone(link: DeepLink, part: string | undefined): DeepLink {
  return link.tab === "draft" && part === "board" ? { ...link, board: true } : link;
}

/** `#nfl-games/{week}/{home}`; null when the address names no game. */
function gameLink(hash: string): DeepLink | null {
  const [, week, home] = /^#?nfl-games\/([1-9]|1[0-8])\/([A-Z]{2,3})$/.exec(hash) ?? [];
  if (week === undefined || home === undefined) return null;
  const game = { week: Number(week), home };
  return { tab: MORE.nfl.id, platform: null, leagueId: null, username: null, game };
}

export function parseDeepLink(hash: string): DeepLink | null {
  return previewLink(hash) ?? gameLink(hash) ?? pageLink(hash);
}

/** `#{tab}/p/{id}`; the tab alone where what follows isn't a player. */
function playerLink(tab: DeepLink, id: string | undefined, more: string | undefined): DeepLink {
  return isPlayerId(id) && more === undefined ? { ...tab, player: id } : tab;
}

/** `#player/{name}`: Waivers, looking that player up. */
function findLink(name: string | undefined, more: string | undefined): DeepLink | null {
  const find = nameIn(name);
  if (find === null || more !== undefined) return null;
  return { tab: "waivers", platform: null, leagueId: null, username: null, find };
}

/** `#preview`: This week, with its preview open. */
function previewLink(hash: string): DeepLink | null {
  if (hash.replace(/^#/, "") !== "preview") return null;
  return { tab: "week", platform: null, leagueId: null, username: null, preview: true };
}

function pageLink(hash: string): DeepLink | null {
  const [tab, platform, leagueId, username] = hash.replace(/^#/, "").split("/");
  if (tab === "player") return findLink(platform, leagueId);
  if (tab === undefined || !LINKED_TABS.has(tab)) return null;
  const none = { tab, platform: null, leagueId: null, username: null } as const;
  if (platform === "p") return playerLink(none, leagueId, username);
  if (platform === "sleeper") {
    if (leagueId === undefined || leagueIdFromInput(leagueId) !== leagueId) return none;
    if (username === undefined || !validUsername(username)) return { ...none, platform };
    return { tab, platform, leagueId, username };
  }
  if (platform !== "espn" && platform !== "yahoo") return tabAlone(none, platform);
  const numbered = leagueId !== undefined && NUMBERED[platform].test(leagueId);
  return { ...none, platform, leagueId: numbered ? leagueId : null };
}

/** Make the linked league the chosen one, as if picked on the page. */
export function chooseLinked(
  store: { getItem(key: string): string | null; setItem(key: string, value: string): void },
  link: DeepLink,
) {
  if (link.platform === null) return;
  savePlatform(store, link.platform);
  if (link.leagueId === null) return;
  if (link.platform === "espn") store.setItem(ESPN_CHOICE_KEY, link.leagueId);
  else if (link.platform === "yahoo") {
    // The same league keeps its saved name.
    if (loadYahooChoice(store)?.leagueId !== link.leagueId) {
      saveYahooChoice(store, { leagueId: link.leagueId, name: "" });
    }
  } else if (link.username !== null) {
    // The same league keeps its saved name.
    const known = loadChoice(store);
    const name = known?.leagueId === link.leagueId ? known.name : undefined;
    saveChoice(
      store,
      name === undefined
        ? { leagueId: link.leagueId, username: link.username }
        : { leagueId: link.leagueId, username: link.username, name },
    );
  }
}

/** The parts of `window` a tapped alert arrives through. */
export interface LinkedPage {
  readonly location: {
    readonly hash: string;
    readonly href: string;
    pathname: string;
    search: string;
  };
  readonly history: {
    /** Kept across the replace, so the open tab survives a reload. */
    readonly state: unknown;
    replaceState(data: unknown, unused: string, url: string): void;
  };
  addEventListener(type: "hashchange", listener: () => void): void;
  removeEventListener(type: "hashchange", listener: () => void): void;
}

/**
 * Addresses a tapped alert asks for: the page's own `#` part, or, when the page is
 * already open, the one the service worker sends it (public/sw.js). Each is passed to
 * `open` once and then taken out of the address bar, so a reload stays where one is.
 */
export function pageLinks(
  page: LinkedPage,
  workers: ServiceWorkerContainer | undefined,
): (open: (hash: string) => void) => () => void {
  return (open) => {
    const follow = (hash: string): void => {
      open(hash);
      page.history.replaceState(
        page.history.state,
        "",
        page.location.pathname + page.location.search,
      );
    };
    const onHash = (): void => follow(page.location.hash);
    const onMessage = (event: MessageEvent): void => {
      const data = event.data as { type?: unknown; url?: unknown } | null;
      if (data?.type !== "ontheclock-open" || typeof data.url !== "string") return;
      follow(new URL(data.url, page.location.href).hash);
    };
    page.addEventListener("hashchange", onHash);
    workers?.addEventListener("message", onMessage);
    workers?.startMessages();
    if (page.location.hash !== "") onHash();
    return () => {
      page.removeEventListener("hashchange", onHash);
      workers?.removeEventListener("message", onMessage);
    };
  };
}
