/** What the settings page does, without `chrome` or a page around it. */
import { hostAnswered, SERVER_OFF } from "../core/host-answer";
import {
  checkServerUrl,
  DEFAULT_SERVER_URL,
  loadServerSettings,
  saveServerSettings,
  type KeyValueStore,
  type ServerSettings,
} from "./settings";

/** Where the privacy notice of the server the extension talks to is, or of
 * Handcuff's own server when the saved address is not one it would use. */
export function privacyHref(serverUrl: string): string {
  return serverPageHref(serverUrl, "/app/privacy/");
}

/** A page (`path`) of the server the extension talks to, or of Handcuff's own server
 * when the saved address is not one it would use. */
export function serverPageHref(serverUrl: string, path: string): string {
  const checked = checkServerUrl(serverUrl);
  const base = checked.ok ? checked.url : DEFAULT_SERVER_URL;
  return `${base}${path}`;
}

export interface Outcome {
  readonly kind: "good" | "bad";
  readonly text: string;
}

/** What `fetch` answers, as far as these steps read it. */
export interface Answer {
  readonly ok: boolean;
  readonly status: number;
  json(): Promise<unknown>;
}

export interface OptionsDeps {
  readonly storage: KeyValueStore;
  /** Ask the browser to let the extension reach `origin`; resolves to the answer. */
  readonly requestOrigin: (originPattern: string) => Promise<boolean>;
  readonly fetch: (
    url: string,
    init: {
      signal: AbortSignal;
      method?: string;
      headers?: Record<string, string>;
      body?: string;
    },
  ) => Promise<Answer>;
}

/** What signing in needs of the browser (`chrome.identity`, `crypto`). */
export interface SignInDeps extends OptionsDeps {
  /** Whether the extension may already reach `originPattern` (no prompt: a prompt
   * needs a click that the steps before it have used up). */
  readonly hasOrigin: (originPattern: string) => Promise<boolean>;
  /** `chrome.identity.getRedirectURL(path)`: the extension's own address. */
  readonly redirectUrl: (path: string) => string;
  /** `chrome.identity.launchWebAuthFlow`: shows the sign-in in a browser window and
   * resolves to the address it ended at (the extension's own), or rejects if it was
   * closed. */
  readonly launchWebAuthFlow: (url: string) => Promise<string | undefined>;
  readonly randomBytes: (count: number) => Uint8Array<ArrayBuffer>;
  readonly sha256: (data: Uint8Array<ArrayBuffer>) => Promise<ArrayBuffer>;
}

export const TEST_TIMEOUT_MS = 6_000;
const SIGN_IN_PATH = "signin";

const NOT_SAVED: Outcome = { kind: "bad", text: "The settings could not be saved." };

export async function save(deps: OptionsDeps, serverUrl: string, token: string): Promise<Outcome> {
  const checked = checkServerUrl(serverUrl.trim() === "" ? DEFAULT_SERVER_URL : serverUrl);
  if (!checked.ok) return { kind: "bad", text: checked.problem };
  if (token.trim().length > 512) return { kind: "bad", text: "That key is too long to be right." };
  if (!(await allowed(deps, checked.origin))) {
    return {
      kind: "bad",
      text: "The browser was not allowed to reach that address, so nothing was saved.",
    };
  }
  const kept = await loadServerSettings(deps.storage).catch(() => null);
  if (kept === null) return NOT_SAVED;
  const email = kept.token === "" ? "" : (kept.signedInAs ?? "");
  const typed = token.trim() !== "";
  // The box for a sign-in's session is always empty, so an empty box is not "sign out".
  if (email !== "" && !typed && sameServer(kept.serverUrl, checked.url)) {
    return { kind: "good", text: `Nothing to save: you're signed in as ${email}.` };
  }
  if (email !== "") await endSession(deps, kept);
  try {
    // A key typed in by hand replaces a sign-in.
    await saveServerSettings(deps.storage, { serverUrl: checked.url, token, signedInAs: "" });
  } catch {
    return NOT_SAVED;
  }
  if (email !== "" && !typed) {
    return { kind: "good", text: "Saved. You're signed out: sign in on this server." };
  }
  return { kind: "good", text: "Saved." };
}

function sameServer(saved: string, url: string): boolean {
  const checked = checkServerUrl(saved);
  return checked.ok && checked.url === url;
}

/** Whether the extension may reach `origin`; it asks the person for any server but
 * its own (the manifest already allows that one). */
async function allowed(deps: OptionsDeps, origin: string): Promise<boolean> {
  try {
    return await deps.requestOrigin(`${origin}/*`);
  } catch {
    return false;
  }
}

/** Ask the server's health page whether it is there. Six seconds at most. */
export async function testConnection(deps: OptionsDeps, serverUrl: string): Promise<Outcome> {
  const checked = checkServerUrl(serverUrl.trim() === "" ? DEFAULT_SERVER_URL : serverUrl);
  if (!checked.ok) return { kind: "bad", text: checked.problem };
  return reachServer(deps, checked.url);
}

/** Whether the server at `serverUrl` offers Sign in with Google (its `/auth/me` says
 * so): `null` when that can't be told (offline, slow, or an older server), so the page
 * keeps offering both ways in. Six seconds at most. */
export async function googleOffered(deps: OptionsDeps, serverUrl: string): Promise<boolean | null> {
  const checked = checkServerUrl(serverUrl.trim() === "" ? DEFAULT_SERVER_URL : serverUrl);
  if (!checked.ok) return null;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TEST_TIMEOUT_MS);
  try {
    const response = await deps.fetch(`${checked.url}/auth/me`, { signal: controller.signal });
    if (!response.ok) return null;
    const body = (await response.json()) as { google?: unknown };
    return typeof body.google === "boolean" ? body.google : null;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/** Can the server at `url` be reached: its health page, six seconds at most. */
function reachServer(deps: OptionsDeps, url: string): Promise<Outcome> {
  return timed(async (signal) => {
    const response = await deps.fetch(`${url}/healthz`, { signal });
    if (response.ok) return { kind: "good", text: "The server answered." };
    if (await hostAnswered(response)) return { kind: "bad", text: SERVER_OFF };
    return {
      kind: "bad",
      text: `The server is having trouble (error ${response.status}). Try again in a few minutes.`,
    };
  }, UNREACHABLE);
}

const UNREACHABLE = "We can't connect. Check your internet, then try again in a few minutes.";

/** What a check of the whole setup found. */
export interface SetupCheck extends Outcome {
  /** True when the extension is ready for a draft room. */
  readonly ready: boolean;
  /** True when the server no longer accepts a sign-in: signing in again is what helps. */
  readonly ended?: boolean;
}

/** Check the whole setup before a draft: the server answers, and it lets in the key or
 * sign-in that is kept (`token`), so a wrong key is found here, not on the clock. Two
 * requests, six seconds at most each. `signedIn` words the answer for a sign-in. */
export async function checkSetup(
  deps: OptionsDeps,
  serverUrl: string,
  token: string,
  signedIn: boolean,
  google: boolean | null = null,
): Promise<SetupCheck> {
  const checked = checkServerUrl(serverUrl.trim() === "" ? DEFAULT_SERVER_URL : serverUrl);
  if (!checked.ok) return { kind: "bad", text: checked.problem, ready: false };
  const reached = await reachServer(deps, checked.url);
  if (reached.kind === "bad") return { ...reached, ready: false };
  const key = token.trim();
  if (key === "" && checked.url === DEFAULT_SERVER_URL) {
    return {
      kind: "bad",
      text:
        google === false
          ? "The server answered, but no access key is saved yet. Paste your access key (otc_…) in step 1 above, then save."
          : "Almost there: sign in with Google in step 1 first.",
      ready: false,
    };
  }
  const answer = await timed(async (signal) => {
    const headers: Record<string, string> = key === "" ? {} : { Authorization: `Bearer ${key}` };
    const response = await deps.fetch(`${checked.url}/api/v1/access`, { signal, headers });
    if (!response.ok && (await hostAnswered(response))) return { kind: "bad", text: SERVER_OFF };
    return accessOutcome(response.status, response.ok ? await readAccount(response) : null);
  }, UNREACHABLE);
  if (answer.kind === "good") return { ...answer, ready: true };
  return {
    kind: "bad",
    text: answer.text === REFUSED ? refusedText(key, signedIn) : answer.text,
    ready: false,
    ...(signedIn && answer.text === REFUSED ? { ended: true } : {}),
  };
}

const REFUSED = "refused";

/** The account's name in the server's answer, if it gives one. */
async function readAccount(response: Answer): Promise<string | null> {
  try {
    const body = (await response.json()) as { account?: unknown };
    return typeof body.account === "string" ? body.account : null;
  } catch {
    return null;
  }
}

/** What the server's answer to the key check means for the person. */
function accessOutcome(status: number, account: string | null): Outcome {
  if (status >= 200 && status < 300) {
    return {
      kind: "good",
      text:
        account === null
          ? "Ready. Now open your ESPN league, or your draft room."
          : `Ready, ${account}. Now open your ESPN league, or your draft room.`,
    };
  }
  switch (status) {
    case 401:
    case 403:
      return { kind: "bad", text: REFUSED };
    case 404:
      return {
        kind: "good",
        text: "The server answered, but it is an older version that can't check keys. The panel will say so if the key is wrong.",
      };
    case 429:
      return {
        kind: "bad",
        text: "Too many tries from this computer. Wait a minute, then check again.",
      };
    case 503:
      return {
        kind: "bad",
        text: "The server is up but isn't letting anyone in yet. Tell the person who invited you.",
      };
    default:
      return {
        kind: "bad",
        text: `The server is having trouble (error ${status}). Try again in a few minutes.`,
      };
  }
}

function refusedText(key: string, signedIn: boolean): string {
  if (signedIn) return "Your sign-in has ended. Sign in again.";
  if (!key.startsWith("otc_")) {
    return "The server didn't accept that access key. Access keys start with otc_: check you copied all of it.";
  }
  return "The server didn't accept that access key. Check you copied all of it, or ask the person who invited you for a new one.";
}

/** Run `work` with a signal that gives up after six seconds; a throw becomes `offline`
 * (or "did not answer in time"). */
async function timed(
  work: (signal: AbortSignal) => Promise<Outcome>,
  offline: string,
): Promise<Outcome> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TEST_TIMEOUT_MS);
  try {
    return await work(controller.signal);
  } catch {
    return {
      kind: "bad",
      text: controller.signal.aborted ? "The server did not answer in time." : offline,
    };
  } finally {
    clearTimeout(timer);
  }
}

function base64url(bytes: Uint8Array): string {
  let text = "";
  for (const byte of bytes) text += String.fromCharCode(byte);
  return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

const REFUSALS: Readonly<Record<string, string>> = {
  not_invited:
    "That Google account is not on the invite list. Ask the person who runs Handcuff to add your email.",
  full: "Handcuff is full right now and not taking new people. Check back later.",
  full_today: "Handcuff is full right now. Try again tomorrow.",
  made_today: "Your account was deleted today. You can sign up again tomorrow.",
  disabled: "That account has been turned off.",
  cancelled: "Sign-in was cancelled.",
};

/** Sign in with Google: the server runs the sign-in and hands this extension a one-use
 * code at its own address; the code and this sign-in's secret (PKCE) become a session
 * that is kept with the other settings, out of reach of web pages. */
export async function signIn(deps: SignInDeps): Promise<Outcome> {
  const settings = await loadServerSettings(deps.storage);
  const checked = checkServerUrl(settings.serverUrl);
  if (!checked.ok) return { kind: "bad", text: checked.problem };
  if (!(await deps.hasOrigin(`${checked.origin}/*`).catch(() => false))) {
    return {
      kind: "bad",
      text: "The extension may not reach that server yet. Save its address below first.",
    };
  }
  const verifier = base64url(deps.randomBytes(48));
  const challenge = base64url(
    new Uint8Array(await deps.sha256(new TextEncoder().encode(verifier))),
  );
  const state = base64url(deps.randomBytes(24));
  const start = new URL(`${checked.url}/auth/google/start`);
  start.search = new URLSearchParams({
    client: "extension",
    redirect_uri: deps.redirectUrl(SIGN_IN_PATH),
    code_challenge: challenge,
    state,
  }).toString();
  let ended: string | undefined;
  try {
    ended = await deps.launchWebAuthFlow(start.toString());
  } catch {
    return { kind: "bad", text: "Sign-in was closed before it finished." };
  }
  const answer = readEnd(ended, deps.redirectUrl(SIGN_IN_PATH), state);
  if ("problem" in answer) return { kind: "bad", text: answer.problem };
  return timed(async (signal) => {
    const response = await deps.fetch(`${checked.url}/auth/extension/token`, {
      signal,
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: answer.code, verifier }),
    });
    if (!response.ok && (await hostAnswered(response))) return { kind: "bad", text: SERVER_OFF };
    if (!response.ok) return { kind: "bad", text: "The server refused the sign-in. Try again." };
    const body = (await response.json()) as { token?: unknown; email?: unknown };
    if (typeof body.token !== "string" || typeof body.email !== "string") {
      return { kind: "bad", text: "The server's answer could not be read." };
    }
    await saveServerSettings(deps.storage, {
      serverUrl: checked.url,
      token: body.token,
      signedInAs: body.email,
    });
    return {
      kind: "good",
      text: `Signed in as ${body.email}. Open a draft page to see the panel.`,
    };
  }, "The server could not be reached. Try again.");
}

/** The code at the address the sign-in ended at, or why there is none. Only an
 * address of this extension's own, carrying the state this sign-in made, counts. */
function readEnd(
  ended: string | undefined,
  expected: string,
  state: string,
): { code: string } | { problem: string } {
  let url: URL;
  try {
    url = new URL(ended ?? "");
  } catch {
    return { problem: "Sign-in did not finish." };
  }
  const home = new URL(expected);
  if (url.origin !== home.origin || url.searchParams.get("state") !== state) {
    return { problem: "Sign-in came back from somewhere unexpected, so it was ignored." };
  }
  const error = url.searchParams.get("error");
  if (error !== null) return { problem: REFUSALS[error] ?? "Sign-in did not finish. Try again." };
  const code = url.searchParams.get("code");
  return code === null || code === "" ? { problem: "Sign-in did not finish." } : { code };
}

/** Ask the server to end the session in `settings`; an unreachable server is let be. */
async function endSession(deps: OptionsDeps, settings: ServerSettings): Promise<void> {
  const checked = checkServerUrl(settings.serverUrl);
  if (!checked.ok || settings.token === "") return;
  await timed(async (signal) => {
    await deps.fetch(`${checked.url}/auth/signout`, {
      signal,
      method: "POST",
      headers: { Authorization: `Bearer ${settings.token}` },
    });
    return { kind: "good", text: "" };
  }, "");
}

/** Sign out: the server ends the session, and it is forgotten here whatever the
 * server said (an unreachable server must not keep anyone signed in on this computer). */
export async function signOut(deps: OptionsDeps): Promise<Outcome> {
  const settings = await loadServerSettings(deps.storage);
  await endSession(deps, settings);
  await saveServerSettings(deps.storage, {
    serverUrl: settings.serverUrl,
    token: "",
    signedInAs: "",
  });
  return { kind: "good", text: "Signed out." };
}
