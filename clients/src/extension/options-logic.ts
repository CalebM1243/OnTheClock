/** What the settings page does, without `chrome` or a page around it. */
import {
  checkServerUrl,
  DEFAULT_SERVER_URL,
  loadServerSettings,
  saveServerSettings,
  type KeyValueStore,
} from "./settings";

/** Where the privacy notice of the server the extension talks to is, or of
 * OnTheClock's own server when the saved address is not one it would use. */
export function privacyHref(serverUrl: string): string {
  const checked = checkServerUrl(serverUrl);
  const base = checked.ok ? checked.url : DEFAULT_SERVER_URL;
  return `${base}/app/privacy/`;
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

export async function save(deps: OptionsDeps, serverUrl: string, token: string): Promise<Outcome> {
  const checked = checkServerUrl(serverUrl.trim() === "" ? DEFAULT_SERVER_URL : serverUrl);
  if (!checked.ok) return { kind: "bad", text: checked.problem };
  if (token.trim().length > 512)
    return { kind: "bad", text: "That token is too long to be right." };
  if (!(await allowed(deps, checked.origin))) {
    return {
      kind: "bad",
      text: "The browser was not allowed to reach that address, so nothing was saved.",
    };
  }
  try {
    // A key typed in by hand replaces a sign-in.
    await saveServerSettings(deps.storage, { serverUrl: checked.url, token, signedInAs: "" });
  } catch {
    return { kind: "bad", text: "The settings could not be saved." };
  }
  return { kind: "good", text: "Saved. Open a Sleeper draft page to see the panel." };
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
  return timed(async (signal) => {
    const response = await deps.fetch(`${checked.url}/healthz`, { signal });
    if (response.ok) return { kind: "good", text: "The server answered." };
    return { kind: "bad", text: `The server answered with an error (${response.status}).` };
  }, "The server could not be reached. Save first if this is a new address.");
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
    "That Google account is not on the invite list. Ask the person who runs OnTheClock to add your email.",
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

/** Sign out: the server ends the session, and it is forgotten here whatever the
 * server said (an unreachable server must not keep anyone signed in on this computer). */
export async function signOut(deps: OptionsDeps): Promise<Outcome> {
  const settings = await loadServerSettings(deps.storage);
  const checked = checkServerUrl(settings.serverUrl);
  if (checked.ok && settings.token !== "") {
    await timed(async (signal) => {
      await deps.fetch(`${checked.url}/auth/signout`, {
        signal,
        method: "POST",
        headers: { Authorization: `Bearer ${settings.token}` },
      });
      return { kind: "good", text: "" };
    }, "");
  }
  await saveServerSettings(deps.storage, {
    serverUrl: settings.serverUrl,
    token: "",
    signedInAs: "",
  });
  return { kind: "good", text: "Signed out." };
}
