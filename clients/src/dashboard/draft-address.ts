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
