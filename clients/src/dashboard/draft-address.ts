/**
 * The draft named in the page's address (`?draft=ID`). One rule for the whole page:
 *
 * - Opening `/app/?draft=ID` follows that draft at once (a link someone was sent).
 * - Opening `/app/` plain connects to nothing, whatever was followed last.
 * - Leaving for the setup form ("Choose another draft", settings) takes `draft` out of the
 *   address, so a reload does not bring the same draft (or its error) back.
 *
 * Only the draft id is ever put in the address, never the access key.
 */

/** The address with `draft` taken out, or the same one when it has none. */
export function withoutDraft(href: string): string {
  const url = new URL(href);
  url.searchParams.delete("draft");
  return url.toString();
}

/** Take `?draft=` out of the browser's address without adding a history entry. */
export function clearDraftFromAddress(
  location: Pick<Location, "href">,
  history: Pick<History, "replaceState" | "state">,
): void {
  let next: string;
  try {
    next = withoutDraft(location.href);
  } catch {
    return;
  }
  if (next !== location.href) history.replaceState(history.state, "", next);
}

/** What `history.state` carries on the entry that following a draft added, so leaving the
 * draft can go back one step instead of piling up entries. */
const FOLLOW_MARK = "ontheclockFollow";

type Where = Pick<Location, "href">;
type Past = Pick<History, "replaceState" | "pushState" | "state" | "back">;

/** The draft named in the address, as written (not checked), or null. */
export function draftInAddress(href: string): string | null {
  try {
    return new URL(href).searchParams.get("draft");
  } catch {
    return null;
  }
}

/** Following `draftId` starts: put it in the address as a new history entry, so a reload
 * brings the draft back and Back leaves it. Nothing changes when the address has it. */
export function followInAddress(location: Where, history: Past, draftId: string): void {
  let url: URL;
  try {
    url = new URL(location.href);
  } catch {
    return;
  }
  // Followed by choice: a name it once had, or gave up, no longer counts.
  renamed.get(history)?.delete(draftId);
  if (url.searchParams.get("draft") === draftId) return;
  url.searchParams.set("draft", draftId);
  history.pushState({ [FOLLOW_MARK]: true }, "", url.toString());
}

/** Drafts that go on under another id. Only the entry the page is on can be renamed; the
 * ones under it (Find or My team open over the draft) are when Back lands on them. */
const renamed = new WeakMap<object, Map<string, string>>();

/** The followed draft goes on under another id: the same history entry names it now, so one
 * Back still leaves the draft. Nothing changes when the address names no draft. */
export function moveInAddress(
  location: Where,
  history: Pick<History, "replaceState" | "state">,
  draftId: string,
): void {
  const was = draftInAddress(location.href);
  if (was === null || was === draftId) return;
  const names = renamed.get(history) ?? new Map<string, string>();
  renamed.set(history, names.set(was, draftId));
  // The id in use now always stands for itself, so no name leads round in a circle.
  names.delete(draftId);
  const url = new URL(location.href);
  url.searchParams.set("draft", draftId);
  history.replaceState(history.state, "", url.toString());
}

/** The draft named where Back or Forward landed, under the id it goes by now: an entry that
 * still has the old one is put right. */
export function landedInAddress(
  location: Where,
  history: Pick<History, "replaceState" | "state">,
): string | null {
  const named = draftInAddress(location.href);
  let now = named;
  for (let next = now; next !== null; next = renamed.get(history)?.get(next) ?? null) now = next;
  if (now !== null && now !== named) moveInAddress(location, history, now);
  return now;
}

/** Leave the draft for the setup form. Returns true when it went back one history entry
 * (the page hears that as a Back), false when the address was cleaned in place. */
export function leaveInAddress(location: Where, history: Past): boolean {
  const state = history.state as Record<string, unknown> | null;
  if (state !== null && typeof state === "object" && state[FOLLOW_MARK] === true) {
    history.back();
    return true;
  }
  clearDraftFromAddress(location, history);
  return false;
}
