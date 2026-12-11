/** What the settings page does, without `chrome` or a page around it. */
import { checkServerUrl, saveServerSettings, type KeyValueStore } from "./settings";

export interface Outcome {
  readonly kind: "good" | "bad";
  readonly text: string;
}

export interface OptionsDeps {
  readonly storage: KeyValueStore;
  /** Ask the browser to let the extension reach `origin`; resolves to the answer. */
  readonly requestOrigin: (originPattern: string) => Promise<boolean>;
  readonly fetch: (
    url: string,
    init: { signal: AbortSignal },
  ) => Promise<{ ok: boolean; status: number }>;
}

export const TEST_TIMEOUT_MS = 6_000;

export async function save(deps: OptionsDeps, serverUrl: string, token: string): Promise<Outcome> {
  const checked = checkServerUrl(serverUrl);
  if (!checked.ok) return { kind: "bad", text: checked.problem };
  if (token.trim().length > 512)
    return { kind: "bad", text: "That token is too long to be right." };
  let allowed: boolean;
  try {
    allowed = await deps.requestOrigin(`${checked.origin}/*`);
  } catch {
    allowed = false;
  }
  if (!allowed) {
    return {
      kind: "bad",
      text: "The browser was not allowed to reach that address, so nothing was saved.",
    };
  }
  try {
    await saveServerSettings(deps.storage, { serverUrl: checked.url, token });
  } catch {
    return { kind: "bad", text: "The settings could not be saved." };
  }
  return { kind: "good", text: "Saved. Open a Sleeper draft page to see the panel." };
}

/** Ask the server's health page whether it is there. Six seconds at most. */
export async function testConnection(deps: OptionsDeps, serverUrl: string): Promise<Outcome> {
  const checked = checkServerUrl(serverUrl);
  if (!checked.ok) return { kind: "bad", text: checked.problem };
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TEST_TIMEOUT_MS);
  try {
    const response = await deps.fetch(`${checked.url}/healthz`, { signal: controller.signal });
    if (response.ok) return { kind: "good", text: "The server answered." };
    return { kind: "bad", text: `The server answered with an error (${response.status}).` };
  } catch {
    return {
      kind: "bad",
      text: controller.signal.aborted
        ? "The server did not answer in time."
        : "The server could not be reached. Save first if this is a new address.",
    };
  } finally {
    clearTimeout(timer);
  }
}
