/** Forgetting the number on the app's icon (site/app-badge.ts). Apart, because signing out
 * is in every page's first script. */
import type { TextStore } from "../dashboard/remembered";

export const BADGE_KEY = "ontheclock.badge.v1";

/** Signing out and switching accounts. The switch itself is this device's, and stays. */
export function clearJobs(store: TextStore): void {
  try {
    const kept = store.getItem(BADGE_KEY);
    if (kept === null) return;
    store.setItem(BADGE_KEY, JSON.stringify({ off: kept.includes('"off":true'), leagues: {} }));
  } catch {
    // Blocked or full storage: app-mode.js finds nothing it can read either.
  }
  void (navigator as { clearAppBadge?: () => Promise<void> }).clearAppBadge?.().catch(() => {});
}
