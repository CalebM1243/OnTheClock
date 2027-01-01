/**
 * Why the settings page was opened, so it can say the one thing that helps: right after
 * install (welcome), or from the toolbar button on some page (what that page is).
 *
 * The background worker works out the hint and keeps it in `chrome.storage.session`
 * (gone when the browser closes, never seen by web pages); the settings page reads it
 * once and clears it. Only the kind of page is kept, never its address.
 */
import { draftRoomFromUrl } from "../core/espn";
import { ago } from "./espn-background-state";
import { leaguePageFromUrl } from "../core/espn-waivers";
import { draftIdFromUrl } from "../core/sleeper";

export type PageHint =
  /** Just installed. */
  | "welcome"
  /** Sent from the league page's offer: the switch that keeps ESPN leagues current. */
  | "keep-espn"
  /** Sent from our Lineup page: the box that lets it set an ESPN lineup (#2010). */
  | "set-lineup"
  /** Sent from the league page's note: the sign-in ran out, so the usual one starts. */
  | "sign-in"
  /** A Sleeper draft page or an ESPN draft room: the panel should be on it. */
  | "draft"
  /** Sleeper, but not a draft page. */
  | "sleeper"
  /** One of the person's ESPN league pages: read for the Lineup and Waivers pages. */
  | "espn-league"
  /** ESPN fantasy, but not the draft room or a league page. */
  | "espn"
  /** Any other page (or one the browser would not name). */
  | "other";

export const PAGE_HINT_KEY = "pageHint";
/** When the league on the page was last read (epoch ms), or "never"; session storage. */
export const PAGE_READ_KEY = "pageHintRead";
const HINTS: readonly PageHint[] = [
  "welcome",
  "keep-espn",
  "set-lineup",
  "sign-in",
  "draft",
  "sleeper",
  "espn-league",
  "espn",
  "other",
];

/** What kind of page `href` is, for the toolbar button. */
export function hintForPage(href: string | undefined): PageHint {
  if (href === undefined || href === "") return "other";
  if (draftIdFromUrl(href) !== null || draftRoomFromUrl(href) !== null) return "draft";
  let host: string;
  try {
    host = new URL(href).hostname;
  } catch {
    return "other";
  }
  if (host === "sleeper.com" || host === "sleeper.app") return "sleeper";
  if (host === "fantasy.espn.com") return leaguePageFromUrl(href) === null ? "espn" : "espn-league";
  return "other";
}

/** A kept hint, if it is one (storage is read back as `unknown`). */
export function readHint(value: unknown): PageHint | null {
  return HINTS.find((hint) => hint === value) ?? null;
}

export interface HintText {
  readonly title: string;
  readonly lines: readonly string[];
}

/** What the settings page says for a hint. Plain text: rendered with textContent. */
export function hintText(hint: PageHint, read?: number | "never", now = Date.now()): HintText {
  switch (hint) {
    case "sign-in":
      return {
        title: "Sign in again or enter a new key",
        lines: ["Do that in step 1 below, then go back to ESPN: your league is sent by itself."],
      };
    case "keep-espn":
      return {
        title: "Keep your league up to date",
        lines: [
          "Tick “Keep my ESPN leagues up to date when ESPN isn't open” below, then say yes to Chrome.",
        ],
      };
    case "set-lineup":
      return {
        title: "Set your ESPN lineup from Handcuff",
        lines: [
          "Tick “Let Handcuff set my ESPN lineup when I tap the button” below, then say yes to Chrome. Then go back to the Lineup page.",
        ],
      };
    case "welcome":
      return {
        title: "Welcome to Handcuff",
        lines: [
          "First agree to what it reads, below. Then sign in and check your setup.",
          "After that, open your draft room on Sleeper or ESPN and the panel appears on its own. In the season, open your ESPN league page and Handcuff reads it for the Lineup and Waivers pages (Sleeper: use the website).",
        ],
      };
    case "draft":
      return {
        title: "You're in a draft room",
        lines: [
          "The panel sits at the right side of the draft page. If you closed it, look for the small Handcuff button at the bottom right.",
          "If nothing is there, check your setup below, then reload the draft page.",
        ],
      };
    case "sleeper":
      return {
        title: "This Sleeper page isn't a draft",
        lines: [
          "Open the draft itself: in your league, choose Draft, or go to an address like sleeper.com/draft/nfl/1234567890. A mock draft works too.",
        ],
      };
    case "espn-league":
      return {
        title: "This is your ESPN league",
        lines: [
          "Handcuff reads it for the Lineup and Waivers pages, and keeps it up to date while Chrome is open.",
          read === undefined || read === "never"
            ? "It hasn't been read yet. Sign in below if you haven't, then reload this page."
            : `Last read ${ago(read, now)}.`,
          "For a draft, open the draft room (Join Draft Room); its address starts with fantasy.espn.com/football/draft.",
        ],
      };
    case "espn":
      return {
        title: "This ESPN page isn't the draft room",
        lines: [
          "Open the draft room from your league page (Join Draft Room), or open your league's page to have it read. A draft room's address starts with fantasy.espn.com/football/draft. ESPN's mock draft rooms work too.",
        ],
      };
    case "other":
      return {
        title: "Handcuff works in draft rooms and ESPN league pages",
        lines: [
          "It runs on Sleeper draft pages (sleeper.com/draft/nfl/…), ESPN fantasy football draft rooms (fantasy.espn.com/football/draft…) and your ESPN league pages (fantasy.espn.com/football/…).",
        ],
      };
  }
}
