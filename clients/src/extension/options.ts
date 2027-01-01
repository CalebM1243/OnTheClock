/** The settings page: glue between its form, `chrome` and `options-logic`. */
import {
  checkSetup,
  googleOffered,
  save,
  serverPageHref,
  signIn,
  signOut,
  testConnection,
  type Outcome,
  type SignInDeps,
} from "./options-logic";
import {
  ENABLED_KEY,
  LEAGUES_KEY,
  STOPPED_BY_PERSON,
  leagueRows,
  readLeagues,
  withLeague,
} from "./espn-background-state";
import { agree, agreed, CONSENT_KEY, CONSENT_MESSAGE, withdraw } from "./consent";
import { ESPN_DENIED_TEXT, espnAccess } from "./espn-access";
import { ATTENTION_KEY, CHECK_MESSAGE, type Attention } from "./freshness";
import {
  BACKGROUND_PERMISSION,
  isOn,
  switchShown,
  turnOff,
  turnOn,
  type KeepRunningDeps,
} from "./keep-running";
import { hintText, PAGE_HINT_KEY, PAGE_READ_KEY, readHint, type PageHint } from "./page-hint";
import {
  DEFAULT_SERVER_URL,
  loadPanelMemory,
  loadServerSettings,
  parsePanelTheme,
  rememberTheme,
  serverFor,
  storeVersion,
  THEME_STORAGE_KEY,
} from "./settings";
import { LINEUP_DENIED_TEXT, lineupAccess } from "./lineup-site";
import { forStoreVersion } from "./store-page";
import { reloadOldWorker } from "./worker-check";

/** The fingerprint of the extension's own code, in a build installed by hand; else null. */
declare const __OTC_EXT__: string | null;

void reloadOldWorker({
  build: __OTC_EXT__,
  ask: () => chrome.runtime.sendMessage({ kind: CONSENT_MESSAGE, action: "ask" }),
  storage: chrome.storage.local,
  reload: () => chrome.runtime.reload(),
});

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
const setupResult = element("setup-result", HTMLDivElement);
const signInButton = element("signin", HTMLButtonElement);
const signOutButton = element("signout", HTMLButtonElement);
const checkButton = element("check", HTMLButtonElement);
const testButton = element("test", HTMLButtonElement);
// The elements are found first: the store version then takes the server address out.
if (storeVersion()) forStoreVersion(document);
/** Whether the saved server offers Sign in with Google; `null` until known, or when it
 * can't be told (then both ways in are offered). */
let google: boolean | null = null;
/** Whether the last check found the sign-in ended: step 1 then offers only signing in. */
let ended = false;
const keyForm = element("key-form", HTMLFormElement);
const keyQuick = element("key-quick", HTMLInputElement);
const buttons = [
  element("save", HTMLButtonElement),
  element("save-key", HTMLButtonElement),
  testButton,
  checkButton,
  element("withdraw", HTMLButtonElement),
  signInButton,
  signOutButton,
];

function show(where: HTMLDivElement, outcome: Outcome | null): void {
  where.dataset.kind = outcome?.kind ?? "";
  where.textContent = outcome?.text ?? "";
}

/** Run `work` with every button off, show its outcome in `where`; after a sign-in or a
 * save that worked, check the whole setup too. */
async function busy(
  where: HTMLDivElement,
  work: () => Promise<Outcome>,
  thenCheck = false,
): Promise<void> {
  for (const button of buttons) button.disabled = true;
  show(where, null);
  let outcome: Outcome | null = null;
  try {
    outcome = await work();
    show(where, outcome);
  } catch {
    show(where, { kind: "bad", text: "Something went wrong. Try again." });
  } finally {
    for (const button of buttons) button.disabled = false;
    await refresh({ fields: false });
  }
  if (thenCheck && outcome?.kind === "good") await check();
}

/** Check the kept settings: the server answers and lets this key or sign-in in. */
async function check(): Promise<void> {
  const settings = await loadServerSettings(chrome.storage.local);
  await busy(setupResult, async () => {
    const found = await checkSetup(
      deps,
      settings.serverUrl,
      settings.token,
      (settings.signedInAs ?? "") !== "",
      google,
    );
    ended = found.ended === true;
    return found;
  });
}

/** Show the saved settings: who is signed in, and (when the page opens) the advanced
 * values. After a button, what the person typed is left alone. */
async function refresh(show: { fields: boolean }): Promise<void> {
  const settings = await loadServerSettings(chrome.storage.local);
  const email = settings.signedInAs ?? "";
  const again = ended && email !== "";
  element("signed-in", HTMLParagraphElement).hidden = email === "" || again;
  // A server without Google sign-in only takes an access key: ask for it right here,
  // not with "Sign in with Google".
  const keyOnly = google === false && email === "";
  element("signed-out", HTMLParagraphElement).hidden = email !== "" || keyOnly;
  keyForm.hidden = !keyOnly || settings.token !== "";
  element("key-saved", HTMLParagraphElement).hidden = !keyOnly || settings.token === "";
  element("email", HTMLElement).textContent = email;
  signInButton.hidden = (email !== "" && !again) || keyOnly;
  // Its own element: setting the button's text would remove the Google mark beside it.
  element("signin-words", HTMLSpanElement).textContent = again
    ? "Sign in again"
    : "Sign in with Google";
  signOutButton.hidden = email === "" || again;
  element("privacy", HTMLAnchorElement).href = serverPageHref(settings.serverUrl, "/app/privacy/");
  element("guide", HTMLAnchorElement).href = serverPageHref(settings.serverUrl, "/app/guide/");
  element("account", HTMLAnchorElement).href = serverPageHref(settings.serverUrl, "/app/account/");
  element("terms", HTMLAnchorElement).href = serverPageHref(settings.serverUrl, "/app/terms/");
  element("phone", HTMLAnchorElement).href = serverPageHref(settings.serverUrl, "/app/");
  element("agree-privacy", HTMLAnchorElement).href = serverPageHref(
    settings.serverUrl,
    "/app/privacy/",
  );
  if (!show.fields) return;
  serverUrl.value = settings.serverUrl === DEFAULT_SERVER_URL ? "" : settings.serverUrl;
  // A sign-in's session is never shown; a key typed in by hand is.
  token.value = email === "" ? settings.token : "";
}

/** Say why the page was opened (just installed, or from the toolbar button on some
 * page), once: the hint is cleared as soon as it is read. */
async function showHint(): Promise<PageHint | null> {
  let kept: Record<string, unknown>;
  try {
    kept = await chrome.storage.session.get([PAGE_HINT_KEY, PAGE_READ_KEY]);
    await chrome.storage.session.remove([PAGE_HINT_KEY, PAGE_READ_KEY]);
  } catch {
    return null;
  }
  const hint = readHint(kept[PAGE_HINT_KEY]);
  if (hint === null) return null;
  const read = kept[PAGE_READ_KEY];
  const text = hintText(hint, typeof read === "number" ? read : "never");
  element("hint-title", HTMLHeadingElement).textContent = text.title;
  const lines = element("hint-lines", HTMLDivElement);
  lines.replaceChildren(
    ...text.lines.map((line) => {
      const paragraph = document.createElement("p");
      paragraph.textContent = line;
      return paragraph;
    }),
  );
  element("hint", HTMLElement).hidden = false;
  if (hint === "set-lineup") void showLineupBox(true);
  return hint;
}

/** The note on ESPN's page asked for a sign-in: start the usual one, but only if the
 * server still refuses what is saved. */
function signInIfAsked(hint: PageHint | null): void {
  // With only an access key there is no sign-in to start: the key box says what to do.
  if (hint === "sign-in" && ended && !signInButton.hidden)
    void busy(accountResult, () => signIn(deps), true);
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  // The address may have changed: what that server offers is asked again.
  // Learned before the setup check that follows, so its wording fits that server.
  void busy(
    result,
    async () => {
      const outcome = await save(deps, serverUrl.value, token.value);
      google = await googleOffered(deps, serverUrl.value);
      return outcome;
    },
    true,
  );
});
// Step 1's key box: the key for the server already saved (Handcuff's own, unless
// another was set under the advanced settings).
keyForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void busy(
    accountResult,
    async () => {
      if (keyQuick.value.trim() === "")
        return { kind: "bad", text: "Paste your access key first." };
      const settings = await loadServerSettings(chrome.storage.local);
      const kept = settings.serverUrl === DEFAULT_SERVER_URL ? "" : settings.serverUrl;
      const outcome = await save(deps, kept, keyQuick.value);
      if (outcome.kind === "good") keyQuick.value = "";
      google = await googleOffered(deps, kept);
      return outcome;
    },
    true,
    // The advanced fields then show the key now saved, so a later Save there keeps it.
  ).then(() => refresh({ fields: true }));
});
testButton.addEventListener("click", () => {
  void busy(result, () => testConnection(deps, serverUrl.value));
});
checkButton.addEventListener("click", () => void check());
signInButton.addEventListener("click", () => {
  void busy(accountResult, () => signIn(deps), true);
});
signOutButton.addEventListener("click", () => {
  void busy(accountResult, () => signOut(deps));
});
/** The first step (consent.ts): until the person agrees, only it shows. */
async function showConsent(): Promise<boolean> {
  const yes = await agreed(chrome.storage.local);
  document.body.dataset.agreed = yes ? "yes" : "no";
  return yes;
}

/** Something is set up already: check it, so a problem shows without a click. */
async function checkWhatIsSaved(): Promise<void> {
  const settings = await loadServerSettings(chrome.storage.local);
  if (settings.token !== "" || settings.serverUrl !== DEFAULT_SERVER_URL) await check();
}

element("agree-button", HTMLButtonElement).addEventListener("click", () => {
  void agree(chrome.storage.local, Date.now()).then(async () => {
    await showConsent();
    // The button pressed is gone: keyboard users go on from the next one.
    (signInButton.hidden ? checkButton : signInButton).focus();
    await checkWhatIsSaved();
  });
});
element("withdraw", HTMLButtonElement).addEventListener("click", () => {
  void withdraw(chrome.storage.local).then(async () => {
    for (const where of [accountResult, setupResult, result]) show(where, null);
    await showConsent();
    element("agree-button", HTMLButtonElement).focus();
  });
});
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && CONSENT_KEY in changes) void showConsent();
});

// The toolbar button pressed again while this page is open: say what that page is.
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "session" && PAGE_HINT_KEY in changes && changes[PAGE_HINT_KEY]?.newValue)
    void showHint().then(async (hint) => {
      // As when the page opens: before agreeing, nothing is asked of the server.
      if (hint !== "sign-in" || !(await showConsent())) return;
      await checkWhatIsSaved();
      signInIfAsked(hint);
    });
});

/** Ask the saved server whether it offers Sign in with Google; without it, step 1 asks
 * for an access key instead. */
async function learnSignIn(): Promise<void> {
  const settings = await loadServerSettings(chrome.storage.local);
  google = await googleOffered(deps, settings.serverUrl);
  await refresh({ fields: false });
}

void refresh({ fields: true }).then(async () => {
  const hint = await showHint();
  await learnSignIn();
  // Before agreeing, the server is asked nothing but whether it offers a sign-in.
  if (!(await showConsent())) return;
  await checkWhatIsSaved();
  signInIfAsked(hint);
});

/** "ESPN leagues kept up to date": the switch, and each league with a Stop button. */
async function showEspnLeagues(): Promise<void> {
  const kept = await chrome.storage.local.get([ENABLED_KEY, LEAGUES_KEY]);
  const reading = kept[ENABLED_KEY] !== false && (await isOn(espnAccess));
  element("espn-on", HTMLInputElement).checked = reading;
  // What step 3 may promise: true only while the reading is on.
  element("agree-later", HTMLLIElement).hidden = !reading;
  element("expect-after", HTMLSpanElement).textContent = reading
    ? "After that it stays up to date by itself."
    : "To keep it up to date after that, tick the box under “ESPN leagues kept up to date”.";
  const rows = leagueRows(readLeagues(kept[LEAGUES_KEY]), Date.now());
  // With the reading switched off nothing is read, so Chrome isn't kept running for it.
  let closed = await isOn(keepRunning);
  if (!reading && closed) closed = (await turnOff(keepRunning)).on;
  element("espn-closed", HTMLInputElement).checked = closed;
  element("espn-closed-box", HTMLElement).hidden = !switchShown(rows, closed, reading);
  element("espn-empty", HTMLParagraphElement).hidden = rows.length > 0;
  element("espn-leagues", HTMLUListElement).replaceChildren(
    ...rows.map((row) => {
      const item = document.createElement("li");
      const text = document.createElement("span");
      text.textContent = row.text;
      item.append(text);
      if (!row.stopped) {
        const stop = document.createElement("button");
        stop.type = "button";
        stop.textContent = "Stop";
        stop.setAttribute("aria-label", `Stop updating league ${row.leagueId}`);
        stop.addEventListener("click", () => {
          void chrome.storage.local.get([LEAGUES_KEY]).then((now) =>
            chrome.storage.local.set({
              [LEAGUES_KEY]: withLeague(readLeagues(now[LEAGUES_KEY]), row.leagueId, {
                problem: STOPPED_BY_PERSON,
              }),
            }),
          );
        });
        item.append(stop);
      }
      return item;
    }),
  );
}

const keepRunning: KeepRunningDeps = {
  contains: () => chrome.permissions.contains({ permissions: [BACKGROUND_PERMISSION] }),
  request: () => chrome.permissions.request({ permissions: [BACKGROUND_PERMISSION] }),
  remove: () => chrome.permissions.remove({ permissions: [BACKGROUND_PERMISSION] }),
};
element("espn-closed", HTMLInputElement).addEventListener("change", (event) => {
  const box = event.target as HTMLInputElement;
  // The request must start in this click, so it is the first thing the handler does.
  const done = box.checked ? turnOn(keepRunning) : turnOff(keepRunning);
  void done.then((outcome) => {
    box.checked = outcome.on;
    element("espn-closed-result", HTMLParagraphElement).textContent = outcome.message;
  });
});
/** The box that lets our Lineup page set an ESPN lineup (#2010). It is there for someone
 * sent from that page, and for anyone who has said yes, so it can be taken back. */
async function showLineupBox(sent = false): Promise<void> {
  const kept = await chrome.storage.local.get([ENABLED_KEY]);
  // It needs the reading above: which team is theirs is known from it, and every change is
  // checked by a read before and after.
  const on = kept[ENABLED_KEY] !== false && (await isOn(lineupAccess));
  element("lineup-on", HTMLInputElement).checked = on;
  if (on || sent) element("lineup-box", HTMLElement).hidden = false;
}
element("lineup-on", HTMLInputElement).addEventListener("change", (event) => {
  const box = event.target as HTMLInputElement;
  // The request must start in this click, so it is the first thing the handler does.
  const done = box.checked ? turnOn(lineupAccess, LINEUP_DENIED_TEXT) : turnOff(lineupAccess);
  void done.then(async (outcome) => {
    if (box.checked && outcome.on) await chrome.storage.local.set({ [ENABLED_KEY]: true });
    box.checked = outcome.on;
    element("lineup-result", HTMLParagraphElement).textContent =
      outcome.message || (outcome.on ? "Done. Go back to the Lineup page." : "");
  });
});
void showLineupBox();
function permissionsChanged(): void {
  void showEspnLeagues();
  void showLineupBox();
}
chrome.permissions.onAdded.addListener(permissionsChanged);
chrome.permissions.onRemoved.addListener(permissionsChanged);
element("espn-on", HTMLInputElement).addEventListener("change", (event) => {
  const box = event.target as HTMLInputElement;
  const said = element("espn-on-result", HTMLParagraphElement);
  said.textContent = "";
  if (!box.checked) {
    void chrome.storage.local.set({ [ENABLED_KEY]: false });
    // Given back where it was asked for; Chrome keeps one the install came with.
    void espnAccess.remove().catch(() => false);
    void turnOff(lineupAccess); // nothing can be checked without the reading
    return;
  }
  // The request must start in this click, so it is the first thing the handler does.
  void turnOn(espnAccess, ESPN_DENIED_TEXT).then(async (outcome) => {
    box.checked = outcome.on;
    said.textContent = outcome.message;
    if (outcome.on) await chrome.storage.local.set({ [ENABLED_KEY]: true });
  });
});
chrome.storage.onChanged.addListener((_changes, area) => {
  if (area === "local") permissionsChanged();
});
void showEspnLeagues();

/** The line at the top saying what needs doing (from freshness.ts); empty when all is well. */
async function showAttention(): Promise<void> {
  const kept = await chrome.storage.local.get([ATTENTION_KEY]);
  const lines = Array.isArray(kept[ATTENTION_KEY]) ? (kept[ATTENTION_KEY] as Attention[]) : [];
  element("attention", HTMLElement).hidden = lines.length === 0;
  element("attention-lines", HTMLDivElement).replaceChildren(
    ...lines.map((line) => {
      const paragraph = document.createElement("p");
      paragraph.textContent = line.text;
      if (line.link === "extension") void addExtensionLink(paragraph);
      return paragraph;
    }),
  );
}

/** " Get it here." after a line that says a newer copy is ready: the server's page. */
async function addExtensionLink(paragraph: HTMLElement): Promise<void> {
  const settings = await loadServerSettings(chrome.storage.local);
  const checked = serverFor(settings);
  if (!checked.ok) return;
  const link = document.createElement("a");
  link.href = `${checked.url}/app/extension/`;
  link.target = "_blank";
  link.rel = "noopener";
  link.textContent = "Get it here.";
  paragraph.append(" ", link);
}
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && ATTENTION_KEY in changes) void showAttention();
});
void showAttention();
// A look at the server now, as the page opens; the line appears when the worker has written it.
void chrome.runtime.sendMessage({ kind: CHECK_MESSAGE }).catch(() => undefined);

/** The colours: the panel on draft pages and this page follow the choice kept in
 * `chrome.storage.sync`. "Same as device" leaves `data-theme` off. */
function showTheme(choice: string): void {
  const theme = parsePanelTheme(choice);
  if (theme === "device") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.dataset.theme = theme;
  for (const radio of document.querySelectorAll<HTMLInputElement>('input[name="colors"]'))
    radio.checked = radio.value === theme;
}
void loadPanelMemory(chrome.storage.sync)
  .then((memory) => showTheme(memory.theme))
  .catch(() => undefined);
for (const radio of document.querySelectorAll<HTMLInputElement>('input[name="colors"]')) {
  radio.addEventListener("change", () => {
    if (!radio.checked) return;
    showTheme(radio.value);
    void rememberTheme(chrome.storage.sync, parsePanelTheme(radio.value)).catch(() => undefined);
  });
}
chrome.storage.onChanged.addListener((changes, area) => {
  const change = changes[THEME_STORAGE_KEY];
  if (area === "sync" && change !== undefined) showTheme(String(change.newValue));
});
