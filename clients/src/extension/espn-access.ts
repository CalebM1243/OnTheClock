/**
 * Whether the extension may ask ESPN's data host for a league by itself (issue #1112).
 *
 * The hand-installed copy has this host from the start. In the Chrome Web Store build it is
 * an **optional** host: nothing is read with no ESPN tab open until the person turns on
 * "keep this up to date" on the settings page and tells Chrome yes. The permission is what
 * is kept; a league page is read through the page itself either way.
 */
import type { KeepRunningDeps } from "./keep-running";

export const ESPN_ORIGIN = "https://lm-api-reads.fantasy.espn.com/*";

export const ESPN_DENIED_TEXT =
  "Chrome did not allow it, so ESPN leagues are only read when you open them.";

/** The permission, in the shape the switches use (keep-running.ts). */
export const espnAccess: KeepRunningDeps = {
  contains: () => chrome.permissions.contains({ origins: [ESPN_ORIGIN] }),
  request: () => chrome.permissions.request({ origins: [ESPN_ORIGIN] }),
  remove: () => chrome.permissions.remove({ origins: [ESPN_ORIGIN] }),
};
