/**
 * Why the settings page was opened, so it can say the one thing that helps: right after
 * install (welcome), or from the toolbar button on some page (what that page is).
 *
 * The background worker works out the hint and keeps it in `chrome.storage.session`
 * (gone when the browser closes, never seen by web pages); the settings page reads it
 * once and clears it. Only the kind of page is kept, never its address.
 */
import { draftRoomFromUrl } from "../core/espn";
import { draftIdFromUrl } from "../core/sleeper";

export type PageHint =
  /** Just installed. */
  | "welcome"
  /** A Sleeper draft page or an ESPN draft room: the panel should be on it. */
  | "draft"
  /** Sleeper, but not a draft page. */
  | "sleeper"
  /** ESPN fantasy, but not the draft room. */
  | "espn"
  /** Any other page (or one the browser would not name). */
  | "other";

export const PAGE_HINT_KEY = "pageHint";
const HINTS: readonly PageHint[] = ["welcome", "draft", "sleeper", "espn", "other"];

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
  if (host === "fantasy.espn.com") return "espn";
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
export function hintText(hint: PageHint): HintText {
  switch (hint) {
    case "welcome":
      return {
        title: "Welcome to OnTheClock",
        lines: [
          "Two steps and you're ready: sign in below, then check your setup.",
          "After that, open your draft room on Sleeper or ESPN and the panel appears on its own.",
        ],
      };
    case "draft":
      return {
        title: "You're in a draft room",
        lines: [
          "The panel sits at the right side of the draft page. If you closed it, look for the small OnTheClock button at the bottom right.",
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
    case "espn":
      return {
        title: "This ESPN page isn't the draft room",
        lines: [
          "Open the draft room from your league page (Join Draft Room). Its address starts with fantasy.espn.com/football/draft. ESPN's mock draft rooms work too.",
        ],
      };
    case "other":
      return {
        title: "OnTheClock works in draft rooms only",
        lines: [
          "It runs on Sleeper draft pages (sleeper.com/draft/nfl/…) and ESPN fantasy football draft rooms (fantasy.espn.com/football/draft…).",
        ],
      };
  }
}
