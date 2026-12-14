/** The settings page: glue between its form, `chrome` and `options-logic`. */
import {
  privacyHref,
  save,
  signIn,
  signOut,
  testConnection,
  type Outcome,
  type SignInDeps,
} from "./options-logic";
import { DEFAULT_SERVER_URL, loadServerSettings } from "./settings";

// See background.ts: the worker closes the saved settings to content scripts when it
// starts. Doing it here as well means it has been done before a token is first saved.
void chrome.storage.local
  .setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" })
  .catch(() => undefined);

const deps: SignInDeps = {
  storage: chrome.storage.local,
  requestOrigin: (origins) => chrome.permissions.request({ origins: [origins] }),
  hasOrigin: (origins) => chrome.permissions.contains({ origins: [origins] }),
  fetch: (url, init) => fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
  redirectUrl: (path) => chrome.identity.getRedirectURL(path),
  launchWebAuthFlow: (url) => chrome.identity.launchWebAuthFlow({ url, interactive: true }),
  randomBytes: (count) => crypto.getRandomValues(new Uint8Array(count)),
  sha256: (data) => crypto.subtle.digest("SHA-256", data),
};

function element<T extends HTMLElement>(id: string, kind: new () => T): T {
  const found = document.getElementById(id);
  if (!(found instanceof kind)) throw new Error(`missing #${id}`);
  return found;
}

const form = element("form", HTMLFormElement);
const serverUrl = element("serverUrl", HTMLInputElement);
const token = element("token", HTMLInputElement);
const result = element("result", HTMLDivElement);
const accountResult = element("account-result", HTMLDivElement);
const signInButton = element("signin", HTMLButtonElement);
const signOutButton = element("signout", HTMLButtonElement);
const buttons = [
  element("save", HTMLButtonElement),
  element("test", HTMLButtonElement),
  signInButton,
  signOutButton,
];

function show(where: HTMLDivElement, outcome: Outcome | null): void {
  where.dataset.kind = outcome?.kind ?? "";
  where.textContent = outcome?.text ?? "";
}

async function busy(where: HTMLDivElement, work: () => Promise<Outcome>): Promise<void> {
  for (const button of buttons) button.disabled = true;
  show(where, null);
  try {
    show(where, await work());
  } catch {
    show(where, { kind: "bad", text: "Something went wrong. Try again." });
  } finally {
    for (const button of buttons) button.disabled = false;
    await refresh({ fields: false });
  }
}

/** Show the saved settings: who is signed in, and (when the page opens) the advanced
 * values. After a button, what the person typed is left alone. */
async function refresh(show: { fields: boolean }): Promise<void> {
  const settings = await loadServerSettings(chrome.storage.local);
  const email = settings.signedInAs ?? "";
  element("signed-in", HTMLParagraphElement).hidden = email === "";
  element("signed-out", HTMLParagraphElement).hidden = email !== "";
  element("email", HTMLElement).textContent = email;
  signInButton.hidden = email !== "";
  signOutButton.hidden = email === "";
  element("privacy", HTMLAnchorElement).href = privacyHref(settings.serverUrl);
  if (!show.fields) return;
  serverUrl.value = settings.serverUrl === DEFAULT_SERVER_URL ? "" : settings.serverUrl;
  // A sign-in's session is never shown; a key typed in by hand is.
  token.value = email === "" ? settings.token : "";
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  void busy(result, () => save(deps, serverUrl.value, token.value));
});
element("test", HTMLButtonElement).addEventListener("click", () => {
  void busy(result, () => testConnection(deps, serverUrl.value));
});
signInButton.addEventListener("click", () => {
  void busy(accountResult, () => signIn(deps));
});
signOutButton.addEventListener("click", () => {
  void busy(accountResult, () => signOut(deps));
});

void refresh({ fields: true });
