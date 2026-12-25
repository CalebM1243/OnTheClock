/**
 * What a person pasted into a league or draft box, named once for both boxes (the Draft
 * page's and the League page's), and the words each wrong paste gets. A link in the words
 * is a page of this site, never built from what was pasted. No browser globals here.
 */
import { draftIdFromInput } from "../core/sleeper";
import { EXTENSION_PAGE } from "../getext/load";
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
export const USERNAME_ON_DRAFT_PAGE: Problem = {
  message: "To find your league by username, use the League page.",
  link: { href: "/app/league/", label: "Open the League page" },
};
export const SIGN_IN_FIRST_TO_FOLLOW: Problem = {
  message: "Sign in first, then follow the draft.",
};

/** What the League page says when a username was found but has no league this season. */
export const noLeaguesYet = (user: string): Problem => ({
  message: `${user.trim()} has no leagues for this season yet. Try a practice draft, or come back when you've joined one.`,
  link: { href: "/app/practice/", label: "Go to Practice" },
});

/** The problem for a paste that is another platform's, or null when it isn't one. */
export function otherPlatform(pasted: Pasted): Problem | null {
  if (pasted === "espn") return ESPN_PASTED;
  if (pasted === "yahoo") return YAHOO_PASTED;
  return null;
}
