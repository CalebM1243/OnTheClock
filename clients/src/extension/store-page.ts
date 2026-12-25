/** The settings page in the Chrome Web Store version: it talks to Handcuff's own server
 * and no other (the store build may ask for no other host), so the fold at the bottom
 * takes an access key only. The hand-installed and development versions keep the server
 * address. */
export const STORE_FOLD_TITLE = "I have an access key";

export function forStoreVersion(page: Document): void {
  for (const id of ["server-field", "test"]) page.getElementById(id)?.remove();
  const say = (id: string, text: string): void => {
    const found = page.getElementById(id);
    if (found !== null) found.textContent = text;
  };
  say("advanced-title", STORE_FOLD_TITLE);
  say("fold-name", STORE_FOLD_TITLE);
  say(
    "advanced-intro",
    "For an access key you were given instead of an invite. It stays on this computer.",
  );
  say("token-note", "An access key (otc_…). Leave empty to sign in with Google instead.");
}
