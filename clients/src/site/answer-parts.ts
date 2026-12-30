/** What every answer in search is made of, and the league it is about (issue #3109). */
import { loadRemembered } from "../dashboard/remembered";
import { ESPN_CHOICE_KEY, chosenLeague, loadPlatform, type Platform } from "../league/choice";
import type { Asking } from "../league/find-player";
import type { PicPlayer } from "../ui/PlayerPic";
import type { BrowserStore } from "./browser-store";
import { keptEspnLeague } from "./espn-names";
import type { FoundName } from "./find-names";
import { loadSetupWithLeague } from "./league-link";

/** What the answers need of the page, handed in by Answer.tsx. */
export interface AskPlace {
  readonly store: BrowserStore;
  /** This tab's own store: a trade on its way to Trades. */
  readonly tab: BrowserStore | Storage;
  readonly fetch: typeof fetch;
  readonly serverUrl: string;
}

/** One man of the answer (or one team, `team`): his number where the page gives one, and a few
 * words. */
export interface ToldRow {
  readonly team?: number;
  readonly player: PicPlayer & { readonly name: string };
  readonly points?: string;
  readonly note?: string;
}

export interface Told {
  readonly headline: string;
  readonly detail?: string;
  readonly rows: readonly ToldRow[];
  /** A read failed: ask again next time. */
  readonly failed?: true;
  /** What one may ask next, as it would be typed. */
  readonly next?: readonly string[];
  /** The league it is about. */
  readonly league?: string;
  readonly go: {
    readonly label: string;
    readonly href: string;
    /** Fills in the page before it opens. */
    readonly before?: () => void;
    /** The page is read again where it is the one that is open. */
    readonly again?: true;
  };
}

export const LEAGUE = "/app/league/";
export const leaguePage = (tab: string): string => `${LEAGUE}#${tab}`;

export interface League extends Asking {
  readonly name: string | undefined;
}

export const tokenOf = (place: AskPlace): string => loadRemembered(place.store).token;

/** The league opened last; null when none was chosen. */
export function lastLeague(place: AskPlace): League | null {
  const { store, serverUrl } = place;
  const platform: Platform = loadPlatform(store);
  const chosen = chosenLeague(store, platform);
  const leagueId = platform === "espn" ? store.getItem(ESPN_CHOICE_KEY) : chosen?.leagueId;
  if (leagueId === null || leagueId === undefined) return null;
  const espn = platform === "espn" ? keptEspnLeague(store, leagueId)?.name : undefined;
  const { source } = loadSetupWithLeague(store);
  const named = source.kind !== "typed" && source.id === leagueId ? source.name : undefined;
  return {
    fetch: place.fetch,
    serverUrl,
    token: tokenOf(place),
    platform,
    leagueId,
    username: chosen?.username ?? null,
    name: chosen?.name ?? named ?? espn,
  };
}

/** The league an answer is about: with another one opened, the question is a new one. */
export const leagueAsked = (place: AskPlace): string => {
  const league = lastLeague(place);
  return league === null ? "" : `${league.platform}:${league.leagueId}`;
};

export const inLeague = (league: League): { readonly league?: string } =>
  league.name === undefined ? {} : { league: league.name };

export const NO_LEAGUE: Told = {
  headline: "Choose your league first.",
  detail: "This answer comes from your league's rosters.",
  rows: [],
  go: { label: "Open League", href: LEAGUE },
};

/** Our server prices pickups in Sleeper and ESPN leagues only. */
export const notHere = (league: League): Told | null =>
  league.platform !== "yahoo"
    ? null
    : {
        headline: "We can answer this for Sleeper and ESPN leagues only.",
        rows: [],
        ...inLeague(league),
        go: { label: "Open League", href: LEAGUE },
      };

export const SIGN_IN: Told = {
  headline: "Sign in to see the answer.",
  rows: [],
  go: { label: "Sign in", href: LEAGUE },
};

/** Said when a read fails: the page's own words, and the page to try there. */
export const failed = (
  message: string | undefined,
  go: Told["go"],
  rows: readonly ToldRow[] = [],
): Told => ({
  headline: message ?? "We couldn't get the answer just now.",
  rows,
  go,
  failed: true,
});

export const plainRow = (player: FoundName): ToldRow => ({ player });

const FREE_SPOTS: ReadonlySet<string> = new Set(["QB", "RB", "WR", "TE", "K", "DEF"]);
/** What to ask next about someone: Player news follows no defenses, and a club is many. */
export const hisNews = (name: string, position: string | null | undefined): readonly string[] =>
  position === "DEF" ? [] : [`${name} news`];
export const whenPlays = (name: string, position: string | null | undefined): string =>
  position === "DEF" ? `When do the ${name} play?` : `When does ${name} play?`;

/** What to ask next where someone else at his position could be had. */
export const bestFree = (position: string | null | undefined): readonly string[] =>
  position !== null && position !== undefined && FREE_SPOTS.has(position)
    ? [`Best free ${position}`]
    : [];
