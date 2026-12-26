/**
 * What a person pasted into a league or draft box, named once for both boxes (the Draft
 * page's and the League page's), and the words each wrong paste gets. A link in the words
 * is a page of this site, never built from what was pasted. No browser globals here.
 */
import { draftIdFromInput } from "../core/sleeper";
import { EXTENSION_PAGE } from "../getext/load";
import { hasThisYearsPlayers } from "./kickoff";
import { leagueIdFromInput } from "./load";

export type Pasted =
  | "sleeper-league"
  | "sleeper-draft"
  /** Digits only: a Sleeper league or a draft, which only Sleeper can say. */
  | "number"
  | "espn"
  | "yahoo"
  | "username"
  | "other";

const USERNAME = /^[A-Za-z0-9_]{1,40}$/;

/** The host of a pasted link, lower case, or null when it isn't one. */
function hostOf(text: string): string | null {
  if (/\s/.test(text) || !text.includes(".")) return null;
  try {
    return new URL(/^https?:\/\//i.test(text) ? text : `https://${text}`).hostname.toLowerCase();
  } catch {
    return null;
  }
}

const isHost = (host: string, name: string): boolean => host === name || host.endsWith(`.${name}`);

export function whatWasPasted(input: string): Pasted {
  const text = input.trim();
  if (text === "") return "other";
  if (/^\d+$/.test(text)) {
    return leagueIdFromInput(text) !== null || draftIdFromInput(text) !== null ? "number" : "other";
  }
  const host = hostOf(text);
  if (host !== null && isHost(host, "espn.com")) return "espn";
  if (host !== null && isHost(host, "yahoo.com")) return "yahoo";
  if (leagueIdFromInput(text) !== null) return "sleeper-league";
  if (draftIdFromInput(text) !== null) return "sleeper-draft";
  return USERNAME.test(text.replace(/^@/, "")) ? "username" : "other";
}

/** A sentence for a box's problem line, and a page to go to for it. */
export interface Problem {
  readonly message: string;
  readonly link?: { readonly href: string; readonly label: string };
  /** A username that is wrong: offer to say where the right one is. */
  readonly where?: true;
}

export const ESPN_PASTED: Problem = {
  message: "That's an ESPN league. ESPN works through our Chrome extension.",
  link: { href: EXTENSION_PAGE, label: "Get the extension" },
};
export const YAHOO_PASTED: Problem = {
  message: "Handcuff works with Sleeper and ESPN, not Yahoo.",
};
/** The same where Yahoo leagues can be chosen. */
export const YAHOO_PASTED_ON: Problem = {
  message: "That's a Yahoo league. Choose Yahoo above.",
};
/** The same on a page that has no Yahoo choice of its own. */
export const YAHOO_PASTED_CHOOSE: Problem = {
  message: "That's a Yahoo league. Choose it on the League page.",
  link: { href: "/app/league/", label: "Open the League page" },
};
export const USERNAME_ON_DRAFT_PAGE: Problem = {
  message: "To find your league by username, use the League page.",
  link: { href: "/app/league/", label: "Open the League page" },
};
export const SIGN_IN_FIRST_TO_FOLLOW: Problem = {
  message: "Sign in first, then follow the draft.",
};

type Link = NonNullable<Problem["link"]>;

const EARLY_TIERS: Link = { href: "/app/board/", label: "See this year's early tier list" };

/** What the League page says when a username was found but has no league this season. Sleeper
 * makes a league anew each year, when its commissioner renews it. So from January to August
 * that is why it isn't here; from September on there is just none. */
export function noLeaguesYet(
  user: string,
  now: number,
): { readonly message: string; readonly links: readonly Link[] } {
  const waiting = new Date(now).getMonth() <= 7;
  const next = waiting
    ? "A league shows up here once its commissioner renews it on Sleeper."
    : "Try a practice draft, or come back when you've joined one.";
  return {
    message: `${user.trim()} has no leagues for this season yet. ${next}`,
    links: [
      { href: "/app/practice/", label: "Go to Practice" },
      // Once this year's player lists are up there is something to look at until then.
      ...(waiting && hasThisYearsPlayers(now) ? [EARLY_TIERS] : []),
    ],
  };
}

/** The problem for a paste that is another platform's, or null when it isn't one. */
export function otherPlatform(pasted: Pasted): Problem | null {
  if (pasted === "espn") return ESPN_PASTED;
  if (pasted === "yahoo") return YAHOO_PASTED;
  return null;
}
