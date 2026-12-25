/**
 * Says when the extension needs something from the person, so that silence means all is
 * well and nobody reloads it "just in case": a small "!" on the toolbar button, and a line
 * at the top of the settings page saying what to do.
 *
 * Three causes:
 * - **Out of date, hand-install copy** (`kind: "hand"`: the zip from /app/extension/): the
 *   server publishes the fingerprint of the extension's own code (`extension` in
 *   build-id.json, scripts/extension-fingerprint.mjs), so a change only to the dashboard
 *   asks for nothing. Same 24 hours, then it says to download the new zip. Nobody else
 *   updates such a copy. A web store build never asks (the store updates it).
 * - **Out of date** (development builds only): the server publishes the fingerprint of the
 *   client source it was built from (`/app/build-id.json`, scripts/source-fingerprint.mjs);
 *   the extension has its own baked in. A copy that differs for more than 24 hours in a row
 *   is out of date: the PC task should have rebuilt it and Chrome reloaded it. The time of
 *   the first difference is kept with the build it was seen on, so a new merge inside the
 *   24 hours doesn't restart the count, and an update of the extension does. A server that
 *   can't be reached, or answers something else than the file, changes nothing. A store
 *   build is updated by the store (which may lag its review) and never asks.
 * - **Sign in again**: the server refused the key or sign-in.
 * - **An ESPN league needs a visit**: espn-background.ts stopped reading it because ESPN
 *   did not accept the login, which opening the league on ESPN again ends. Leagues that
 *   are gone, past their season, or while the background reading is switched off, say
 *   nothing: a visit would not change them.
 *
 * Checked every 6 hours, when the settings page opens, when the key or server changes and
 * (the leagues and the on/off switch only re-read what is kept) when they change. No
 * notifications and no new permission.
 */
import { AUTH_PROBLEM, ENABLED_KEY, seasonEnd } from "./espn-background-state";
import type { RememberedLeague } from "./espn-background-state";
import { AGREE_FIRST, CONSENT_KEY } from "./consent";
import { SERVER_KEYS, SIGN_IN_FIRST } from "./settings";
import type { KeyValueStore } from "./settings";

export const FRESHNESS_ALARM = "ontheclock-freshness";
export const FRESHNESS_MINUTES = 6 * 60;
export const OUT_OF_DATE_AFTER_MS = 24 * 3_600_000;
export const BUILD_ID_PATH = "/app/build-id.json";
/** In `chrome.storage.local`: when the first difference was seen, and on which build. */
export const STALE_KEY = "freshnessDiffSince";
/** In `chrome.storage.local`: whether the server refused the key or sign-in at the last look. */
export const REFUSED_KEY = "freshnessRefused";
/** What the settings page shows (written by the worker, read by the page). */
export const ATTENTION_KEY = "freshnessAttention";
/** No key is saved (never signed in, or signed out): nothing was refused. */
export const NO_KEY = "no-key";
export const CHECK_MESSAGE = "ontheclock-check-freshness";

export interface Attention {
  readonly kind: "out-of-date" | "agree" | "sign-in" | "league";
  readonly text: string;
  /** A page on the server that helps ("extension": /app/extension/). */
  readonly link?: "extension";
}

/** What a hand-install copy says when the server has a newer one. */
export const HAND_OUT_OF_DATE =
  "A newer Handcuff is ready. Download it, replace the folder's contents, then press the " +
  "round arrow on chrome://extensions.";

const FINGERPRINT = /^[0-9a-f]{64}$/;

/** The fingerprint in the server's answer, or null for anything else (an HTML page, an
 * older server). */
export function remoteSource(
  body: unknown,
  field: "source" | "extension" = "source",
): string | null {
  if (typeof body !== "object" || body === null) return null;
  const source = (body as Record<string, unknown>)[field];
  return typeof source === "string" && FINGERPRINT.test(source) ? source : null;
}

interface Diff {
  readonly since: number;
  readonly builtAs: string;
}

function readDiff(raw: unknown): Diff | null {
  if (typeof raw !== "object" || raw === null) return null;
  const v = raw as { since?: unknown; builtAs?: unknown };
  return typeof v.since === "number" && typeof v.builtAs === "string"
    ? { since: v.since, builtAs: v.builtAs }
    : null;
}

/** The weekday of a time, for "since Tue". */
function weekday(time: number): string {
  return new Date(time).toLocaleDateString("en-US", { weekday: "short" });
}

export interface FreshnessDeps {
  readonly local: KeyValueStore;
  /** Whether the person has agreed to what is read and sent (absent: they have). */
  readonly agreed?: () => Promise<boolean>;
  readonly now: () => number;
  /** The fingerprint baked into this build; null in a web store build. */
  readonly builtSource: string | null;
  /** "hand": a zip installed by hand (the fingerprint is the extension's own code);
   * "home": a development build (the fingerprint is all of the client source). */
  readonly kind?: "home" | "hand";
  /** The server's published fingerprint, or null when it can't be read (offline, no such
   * file, an HTML page). Only asked in a development build. */
  readonly fetchRemote: () => Promise<string | null>;
  /** The server's answer to the key check: its HTTP status; null when it can't be
   * reached (nothing changes then); NO_KEY when there is no key to check. */
  readonly accessStatus: () => Promise<number | typeof NO_KEY | null>;
  /** Put "!" on the toolbar button, or take it off. */
  readonly setBadge: (text: string) => Promise<void>;
}

export class Freshness {
  private checking: Promise<Attention[]> | null = null;
  private again = false;

  constructor(private readonly deps: FreshnessDeps) {}

  /** Look at the server (checks that overlap share one look), and show the result. */
  check(): Promise<Attention[]> {
    this.checking ??= this.run();
    return this.checking;
  }

  /** The key or server changed: look again. A look already under way holds the old key's
   * answer, so it is followed by a second one. */
  settingsChanged(): Promise<Attention[]> {
    this.again = true;
    return this.check();
  }

  private async run(): Promise<Attention[]> {
    try {
      let lines: Attention[];
      do {
        this.again = false;
        lines = await this.look();
      } while (this.again);
      return lines;
    } finally {
      this.checking = null;
    }
  }

  private async look(): Promise<Attention[]> {
    const { local, now, builtSource } = this.deps;
    if (builtSource !== null) {
      const remote = await this.deps.fetchRemote().catch(() => null);
      if (remote !== null) {
        const kept = readDiff((await local.get([STALE_KEY]))[STALE_KEY]);
        if (remote === builtSource) {
          if (kept !== null) await local.set({ [STALE_KEY]: null });
        } else if (kept === null || kept.builtAs !== builtSource) {
          await local.set({ [STALE_KEY]: { since: now(), builtAs: builtSource } });
        }
      }
    }
    const status = await this.deps.accessStatus().catch(() => null);
    // Only a refusal sets the mark and only a 2xx (or no key at all) clears it: a 429 or a
    // 5xx reached the server, but it didn't judge the key, so what was known stays.
    if (status === 401 || status === 403) await local.set({ [REFUSED_KEY]: true });
    else if (status === NO_KEY || (status !== null && status >= 200 && status < 300)) {
      await local.set({ [REFUSED_KEY]: false });
    }
    return this.show();
  }

  /** Work out what needs doing from what is kept, write it for the settings page and set
   * the toolbar mark. Also called when the ESPN leagues change. */
  async show(): Promise<Attention[]> {
    const { local, now, builtSource } = this.deps;
    const hand = this.deps.kind === "hand";
    const kept = await local.get([STALE_KEY, REFUSED_KEY, LEAGUES, ENABLED_KEY]);
    const lines: Attention[] = [];
    const diff = readDiff(kept[STALE_KEY]);
    if (
      builtSource !== null &&
      diff !== null &&
      diff.builtAs === builtSource &&
      now() - diff.since > OUT_OF_DATE_AFTER_MS
    ) {
      lines.push(
        hand
          ? { kind: "out-of-date", text: HAND_OUT_OF_DATE, link: "extension" }
          : {
              kind: "out-of-date",
              text:
                `This copy is older than the newest one (since ${weekday(diff.since)}). Your PC should ` +
                "have updated it: run the home setup command, then press Reload on chrome://extensions.",
            },
      );
    }
    if ((await this.deps.agreed?.()) === false) {
      lines.push({ kind: "agree", text: AGREE_FIRST });
    }
    if (kept[REFUSED_KEY] === true) {
      lines.push({ kind: "sign-in", text: "Sign in again." });
    }
    const reading = kept[ENABLED_KEY] !== false;
    for (const league of reading ? needVisit(kept[LEAGUES], now()) : []) {
      lines.push({ kind: "league", text: `Open league ${league.leagueId} on ESPN once.` });
    }
    await local.set({ [ATTENTION_KEY]: lines });
    await this.deps.setBadge(lines.length > 0 ? "!" : "").catch(() => undefined);
    return lines;
  }
}

const LEAGUES = "espnBackgroundLeagues";

/** The kept ESPN leagues that stopped because ESPN refused the login and whose season
 * isn't over: opening the league on ESPN ends that. A deleted league, or one without your
 * team, can't be ended by a visit (the league page sends nothing), and after the season a
 * visit changes nothing. */
export function needVisit(raw: unknown, now: number): RememberedLeague[] {
  if (!Array.isArray(raw)) return [];
  return (raw as RememberedLeague[]).filter(
    (league) =>
      league?.problem === AUTH_PROBLEM &&
      typeof league.season === "number" &&
      now < seasonEnd(league.season),
  );
}

/** Create the 6-hour alarm only when it isn't there (the worker restarts often, and
 * creating an alarm again starts its period over). */
export async function ensureFreshnessAlarm(alarms: {
  get: (name: string) => Promise<unknown>;
  create: (name: string, info: { periodInMinutes: number }) => unknown;
}): Promise<boolean> {
  if ((await alarms.get(FRESHNESS_ALARM)) !== undefined) return false;
  await alarms.create(FRESHNESS_ALARM, { periodInMinutes: FRESHNESS_MINUTES });
  return true;
}

/** What the worker does when an alarm rings: the freshness one asks for a look. */
export function onFreshnessAlarm(name: string, freshness: Pick<Freshness, "check">): boolean {
  if (name !== FRESHNESS_ALARM) return false;
  void freshness.check();
  return true;
}

/** What the worker does when `chrome.storage` changes: a new key or server needs a new
 * look at the server; a change to the leagues or the on/off switch only re-reads what is
 * kept. */
export function onFreshnessStorage(
  changes: Record<string, unknown>,
  area: string,
  freshness: Pick<Freshness, "show" | "settingsChanged">,
): void {
  if (area !== "local") return;
  if ([...SERVER_KEYS, CONSENT_KEY].some((key) => key in changes)) void freshness.settingsChanged();
  else if (LEAGUES in changes || ENABLED_KEY in changes) void freshness.show();
}

type Server = { ok: true; url: string; token: string } | { ok: false; problem: string };
type Fetch = (
  url: string,
  init: { headers?: Record<string, string>; signal: AbortSignal },
) => Promise<{ status: number; ok: boolean; json(): Promise<unknown> }>;
const REQUEST_MS = 10_000;

async function timed<T>(work: (signal: AbortSignal) => Promise<T>): Promise<T | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_MS);
  try {
    return await work(controller.signal);
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/** The fingerprint the server publishes, or null (no server set up, unreachable, no such
 * file, an HTML page). Sends no key: the file is public. */
export function fetchBuildId(
  server: Server,
  fetchFn: Fetch,
  field: "source" | "extension" = "source",
): Promise<string | null> {
  if (!server.ok) return Promise.resolve(null);
  return timed(async (signal) => {
    const reply = await fetchFn(`${server.url}${BUILD_ID_PATH}`, { signal });
    return reply.ok ? remoteSource(await reply.json(), field) : null;
  });
}

/** The status of the server's key check; NO_KEY without a saved key (nothing to ask, and
 * nothing was refused); null when the server can't be reached. */
export function fetchAccessStatus(
  server: Server,
  fetchFn: Fetch,
): Promise<number | typeof NO_KEY | null> {
  if (!server.ok) return Promise.resolve(server.problem === SIGN_IN_FIRST ? NO_KEY : null);
  if (server.token === "") return Promise.resolve(NO_KEY);
  const headers = { Authorization: `Bearer ${server.token}` };
  return timed(
    async (signal) => (await fetchFn(`${server.url}/api/v1/access`, { headers, signal })).status,
  );
}
