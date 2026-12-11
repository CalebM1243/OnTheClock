/**
 * What the extension remembers, and the checks on it, in two places:
 *
 * - The server's address and the access token, in `chrome.storage.local`: on this
 *   computer only, never synced. The background worker closes that area to content
 *   scripts (`TRUSTED_CONTEXTS`), so only the worker and the settings page can read
 *   the token; code running in a Sleeper page cannot, even the extension's own.
 * - What the panel remembers (the person's team per draft, whether it is folded
 *   away), in `chrome.storage.sync`, which content scripts may use. It holds
 *   nothing secret. The browser may copy it to the person's other computers.
 */

export interface ServerSettings {
  /** e.g. `https://example.up.railway.app`; empty until the person saves one. */
  readonly serverUrl: string;
  readonly token: string;
}

export const SERVER_KEYS = ["serverUrl", "token"] as const;

/** The least of a `chrome.storage` area that is used; tests pass a plain object. */
export interface KeyValueStore {
  get(keys: string[]): Promise<Record<string, unknown>>;
  set(items: Record<string, unknown>): Promise<void>;
}

export type UrlCheck =
  | { readonly ok: true; readonly url: string; readonly origin: string }
  | { readonly ok: false; readonly problem: string };

/** A server address the person typed: tidy it, or say what is wrong with it. Plain
 * http is allowed for this computer only, so a token is never sent in the clear
 * across a network. */
export function checkServerUrl(text: string): UrlCheck {
  const trimmed = text.trim();
  if (trimmed === "") return { ok: false, problem: "Enter the server's address." };
  let url: URL;
  try {
    url = new URL(trimmed);
  } catch {
    return { ok: false, problem: "That is not a web address. It should start with https://" };
  }
  const local = url.hostname === "localhost" || url.hostname === "127.0.0.1";
  if (url.protocol !== "https:" && !(url.protocol === "http:" && local)) {
    return {
      ok: false,
      problem: "The address must start with https:// (http:// only for localhost).",
    };
  }
  if (url.username !== "" || url.password !== "") {
    return { ok: false, problem: "The address must not contain a name or password." };
  }
  if (url.search !== "" || url.hash !== "") {
    return { ok: false, problem: "The address must not contain ? or #." };
  }
  const path = url.pathname.replace(/\/+$/, "");
  return { ok: true, url: `${url.origin}${path}`, origin: url.origin };
}

export async function loadServerSettings(store: KeyValueStore): Promise<ServerSettings> {
  const raw = await store.get([...SERVER_KEYS]);
  return {
    serverUrl: typeof raw.serverUrl === "string" ? raw.serverUrl : "",
    token: typeof raw.token === "string" ? raw.token : "",
  };
}

export async function saveServerSettings(
  store: KeyValueStore,
  settings: ServerSettings,
): Promise<void> {
  await store.set({ serverUrl: settings.serverUrl, token: settings.token.trim() });
}

/** What the panel remembers per draft page: the person's team, and whether the
 * panel is folded away. At most `MAX_DRAFTS` drafts are remembered. The content
 * script reads and writes this itself, so it is never kept with the token. */
export interface PanelMemory {
  readonly slots: Readonly<Record<string, number>>;
  readonly collapsed: boolean;
}

const MAX_DRAFTS = 50;

export async function loadPanelMemory(store: KeyValueStore): Promise<PanelMemory> {
  const raw = await store.get(["slots", "collapsed"]);
  const slots: Record<string, number> = {};
  if (typeof raw.slots === "object" && raw.slots !== null) {
    for (const [draftId, slot] of Object.entries(raw.slots as Record<string, unknown>)) {
      if (
        /^\d{1,25}$/.test(draftId) &&
        Number.isInteger(slot) &&
        (slot as number) >= 1 &&
        (slot as number) <= 64
      ) {
        slots[draftId] = slot as number;
      }
    }
  }
  return { slots, collapsed: raw.collapsed === true };
}

export async function rememberSlot(
  store: KeyValueStore,
  draftId: string,
  slot: number,
): Promise<void> {
  const memory = await loadPanelMemory(store);
  const entries = Object.entries(memory.slots).filter(([id]) => id !== draftId);
  entries.push([draftId, slot]);
  // The oldest go first (object keys keep the order they were added in).
  await store.set({ slots: Object.fromEntries(entries.slice(-MAX_DRAFTS)) });
}

export async function rememberCollapsed(store: KeyValueStore, collapsed: boolean): Promise<void> {
  await store.set({ collapsed });
}
