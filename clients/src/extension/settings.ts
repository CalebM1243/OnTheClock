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
  /** e.g. `https://example.up.railway.app`; Handcuff's own server unless the person
   * saved another. */
  readonly serverUrl: string;
  /** What the server is sent as `Authorization: Bearer`: the session from signing in
   * with Google (`ots_…`), or an access key typed in by hand (`otc_…`). */
  readonly token: string;
  /** The email signed in with Google, if the token is a sign-in's session. */
  readonly signedInAs?: string;
  /** Whether the person has agreed to what is read and sent (consent.ts). Read with the
   * settings, never written with them. */
  readonly agreed?: boolean;
}

/** Handcuff's server, built in so nobody has to type an address. The manifest lets
 * the extension reach it without asking. */
export const DEFAULT_SERVER_URL = "https://ontheclock-production.up.railway.app";

export const SERVER_KEYS = ["serverUrl", "token", "signedInAs"] as const;

/** The least of a `chrome.storage` area that is used; tests pass a plain object. */
export interface KeyValueStore {
  get(keys: string[]): Promise<Record<string, unknown>>;
  set(items: Record<string, unknown>): Promise<void>;
}

import { AGREE_FIRST, CONSENT_KEY, hasAgreed } from "./consent";

export { checkServerUrl, type UrlCheck } from "../core/server-url";
import { checkServerUrl } from "../core/server-url";

export const SIGN_IN_FIRST =
  "Sign in first: open Handcuff's settings and sign in with Google, or enter your access key there.";

/** Where to connect with these settings, or why not: no server, a bad address, or
 * Handcuff's own server without a sign-in (it would only refuse). A server of the
 * person's own may have no keys, so it is tried without one. */
export function serverFor(
  settings: ServerSettings,
): { readonly ok: true; readonly url: string } | { readonly ok: false; readonly problem: string } {
  // The one gate every send goes through: nothing leaves before the person has agreed.
  if (settings.agreed === false) return { ok: false, problem: AGREE_FIRST };
  if (settings.serverUrl === "") return { ok: false, problem: "Nothing is set up yet." };
  const checked = checkServerUrl(settings.serverUrl);
  if (!checked.ok) return checked;
  if (settings.token === "" && checked.origin === new URL(DEFAULT_SERVER_URL).origin) {
    return { ok: false, problem: SIGN_IN_FIRST };
  }
  return { ok: true, url: checked.url };
}

/** Set by the build (scripts/build-extension.mjs): true in the Chrome Web Store version. */
declare const __OTC_WEBSTORE__: boolean;

export function storeVersion(): boolean {
  return typeof __OTC_WEBSTORE__ !== "undefined" && __OTC_WEBSTORE__;
}

export async function loadServerSettings(store: KeyValueStore): Promise<ServerSettings> {
  const raw = await store.get([...SERVER_KEYS, CONSENT_KEY]);
  const saved = typeof raw.serverUrl === "string" ? raw.serverUrl.trim() : "";
  // The store version talks to Handcuff's server only. A key or sign-in kept for another
  // server is that server's, so it is not used either.
  const elsewhere = storeVersion() && saved !== "" && saved !== DEFAULT_SERVER_URL;
  return {
    serverUrl: saved === "" || elsewhere ? DEFAULT_SERVER_URL : saved,
    token: !elsewhere && typeof raw.token === "string" ? raw.token : "",
    signedInAs: !elsewhere && typeof raw.signedInAs === "string" ? raw.signedInAs : "",
    agreed: hasAgreed(raw[CONSENT_KEY]),
  };
}

export async function saveServerSettings(
  store: KeyValueStore,
  settings: ServerSettings,
): Promise<void> {
  await store.set({
    serverUrl: settings.serverUrl,
    token: settings.token.trim(),
    signedInAs: settings.signedInAs ?? "",
  });
}

/** What the panel remembers per draft page: the person's team, and whether the
 * panel is folded away. At most `MAX_DRAFTS` drafts are remembered. The content
 * script reads and writes this itself, so it is never kept with the token. */
export interface PanelMemory {
  readonly slots: Readonly<Record<string, number>>;
  /** The manager held in each remembered column: when the draft order changes, the
   * team stays the person's and only its column moves. Missing for old entries. */
  readonly managers: Readonly<Record<string, string>>;
  readonly collapsed: boolean;
  /** The colours the person chose for the panel on draft pages: "device" (the default),
   * "light" or "dark". Separate from the website's choice: the extension cannot read the
   * website's storage without a new permission. */
  readonly theme: PanelThemeChoice;
}

export type PanelThemeChoice = "device" | "light" | "dark";

/** The word kept for the theme; anything else found there counts as "device". */
export function parsePanelTheme(raw: unknown): PanelThemeChoice {
  return raw === "light" || raw === "dark" ? raw : "device";
}

const MAX_DRAFTS = 50;

/** The key in `chrome.storage.sync` that holds the panel's colour choice. */
export const THEME_STORAGE_KEY = "theme";

export async function loadPanelMemory(store: KeyValueStore): Promise<PanelMemory> {
  const raw = await store.get(["slots", "managers", "collapsed", THEME_STORAGE_KEY]);
  const slots = savedSlots(raw.slots);
  return {
    slots,
    managers: savedManagers(raw.managers, slots),
    collapsed: raw.collapsed === true,
    theme: parsePanelTheme(raw[THEME_STORAGE_KEY]),
  };
}

/** The saved columns: only real drafts and board columns. */
function savedSlots(raw: unknown): Record<string, number> {
  const slots: Record<string, number> = {};
  if (typeof raw !== "object" || raw === null) return slots;
  for (const [draftId, slot] of Object.entries(raw as Record<string, unknown>)) {
    if (
      (/^\d{1,25}$/.test(draftId) || /^espn-[0-9a-f]{32}$/.test(draftId)) &&
      Number.isInteger(slot) &&
      (slot as number) >= 1 &&
      (slot as number) <= 64
    ) {
      slots[draftId] = slot as number;
    }
  }
  return slots;
}

/** The saved managers: text, and only for a draft that still has a team. */
function savedManagers(raw: unknown, slots: Record<string, number>): Record<string, string> {
  const managers: Record<string, string> = {};
  if (typeof raw !== "object" || raw === null) return managers;
  for (const [draftId, manager] of Object.entries(raw as Record<string, unknown>)) {
    if (
      Object.hasOwn(slots, draftId) &&
      typeof manager === "string" &&
      manager.length >= 1 &&
      manager.length <= 100
    ) {
      managers[draftId] = manager;
    }
  }
  return managers;
}

/** Remember the team chosen for a draft: its column, and (when known) its manager. A
 * choice made by hand leaves the manager out; the next live board fills it in. */
export async function rememberSlot(
  store: KeyValueStore,
  draftId: string,
  slot: number,
  managerId: string | null = null,
): Promise<void> {
  const memory = await loadPanelMemory(store);
  const entries = Object.entries(memory.slots).filter(([id]) => id !== draftId);
  entries.push([draftId, slot]);
  // The oldest go first (object keys keep the order they were added in).
  const slots = Object.fromEntries(entries.slice(-MAX_DRAFTS));
  const managers = Object.fromEntries(
    Object.entries(memory.managers).filter(([id]) => id !== draftId && id in slots),
  );
  if (managerId !== null) managers[draftId] = managerId;
  await store.set({ slots, managers });
}

/** Forget the team for a draft (it is no longer in the draft). */
export async function forgetSlot(store: KeyValueStore, draftId: string): Promise<void> {
  const memory = await loadPanelMemory(store);
  const slots = Object.fromEntries(Object.entries(memory.slots).filter(([id]) => id !== draftId));
  const managers = Object.fromEntries(
    Object.entries(memory.managers).filter(([id]) => id !== draftId),
  );
  await store.set({ slots, managers });
}

export async function rememberCollapsed(store: KeyValueStore, collapsed: boolean): Promise<void> {
  await store.set({ collapsed });
}

export async function rememberTheme(store: KeyValueStore, theme: PanelThemeChoice): Promise<void> {
  await store.set({ [THEME_STORAGE_KEY]: theme });
}
