/** The settings page: glue between its form, `chrome` and `options-logic`. */
import { save, testConnection, type OptionsDeps, type Outcome } from "./options-logic";
import { loadServerSettings } from "./settings";

// See background.ts: the worker closes the saved settings to content scripts when it
// starts. Doing it here as well means it has been done before a token is first saved.
void chrome.storage.local
  .setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" })
  .catch(() => undefined);

const deps: OptionsDeps = {
  storage: chrome.storage.local,
  requestOrigin: (origins) => chrome.permissions.request({ origins: [origins] }),
  fetch: (url, init) => fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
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
const buttons = [element("save", HTMLButtonElement), element("test", HTMLButtonElement)];

function show(outcome: Outcome | null): void {
  result.dataset.kind = outcome?.kind ?? "";
  result.textContent = outcome?.text ?? "";
}

async function busy(work: () => Promise<Outcome>): Promise<void> {
  for (const button of buttons) button.disabled = true;
  show(null);
  try {
    show(await work());
  } catch {
    show({ kind: "bad", text: "Something went wrong. Try again." });
  } finally {
    for (const button of buttons) button.disabled = false;
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  void busy(() => save(deps, serverUrl.value, token.value));
});
element("test", HTMLButtonElement).addEventListener("click", () => {
  void busy(() => testConnection(deps, serverUrl.value));
});

void loadServerSettings(chrome.storage.local).then((settings) => {
  serverUrl.value = settings.serverUrl;
  token.value = settings.token;
});
