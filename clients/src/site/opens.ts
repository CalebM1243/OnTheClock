/**
 * A page that is now a view of another (`opens` in its page.json, issue #3008): its old
 * address sends the visitor on. Delete the line and the old page draws as before.
 */

/** Only an address of ours may stand in `opens` (scripts/pages.mjs checks the same). */
export const OURS = /^\/app\/[a-z-]+\/(\?view=[a-z]+)?$/;

/** The team and the number of days an address asks for: only values we know. */
export function askedDepth(search: string): { readonly club: string; readonly days: 30 | 60 } {
  const asked = new URLSearchParams(search);
  const club = asked.get("club") ?? "";
  return {
    club: /^[A-Z]{2,3}$/.test(club) ? club : "",
    days: asked.get("days") === "30" ? 30 : 60,
  };
}

/** Where `opens` leads with the settings this address carries; null to stay. */
export function onward(opens: string | undefined, search: string): string | null {
  if (opens === undefined || !OURS.test(opens)) return null;
  // Only a view of a page takes settings along.
  if (!opens.includes("?")) return opens;
  const { club, days } = askedDepth(search);
  return `${opens}${club === "" ? "" : `&club=${club}`}${days === 30 ? "&days=30" : ""}`;
}

/** True when the visitor was sent on, so nothing should be drawn. */
export function sentOn(page: object, at: Pick<Location, "search" | "replace"> = location): boolean {
  const to = onward((page as { readonly opens?: string }).opens, at.search);
  if (to === null) return false;
  at.replace(to);
  return true;
}
