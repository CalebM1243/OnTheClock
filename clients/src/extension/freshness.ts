/**
 * Says when the extension needs something from the person, so that silence means all is
 * well and nobody reloads it "just in case": a small "!" on the toolbar button, and a line
 * at the top of the settings page saying what to do.
 *
 * Three causes:
 * - **Out of date** (development builds only): the server publishes the fingerprint of the
 *   client source it was built from (`/app/build-id.json`, scripts/source-fingerprint.mjs);
 *   the extension has its own baked in. A copy that differs for more than 24 hours in a row
 *   is out of date: the PC task should have rebuilt it and Chrome reloaded it. The time of
 *   the first difference is kept with the build it was seen on, so a new merge inside the
 *   24 hours doesn't restart the count, and an update of the extension does. A server that
 *   can't be reached, or answers something else than the file, changes nothing. A store
 *   build is updated by the store (which may lag its review) and never asks.
 * - **Sign in again**: the server refused the key or sign-in.
 * - **An ESPN league needs a visit** (espn-background.ts stopped reading it).
 *
 * Checked every 6 hours, when the settings page opens and when the leagues change. No
 * notifications and no new permission.
 */
import { AUTH_PROBLEM, GONE_PROBLEM, TEAM_PROBLEM } from "./espn-background-state";
import type { RememberedLeague } from "./espn-background-state";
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
export const CHECK_MESSAGE = "ontheclock-check-freshness";

export interface Attention {
  readonly kind: "out-of-date" | "sign-in" | "league";
  readonly text: string;
}

const FINGERPRINT = /^[0-9a-f]{64}$/;

/** The fingerprint in the server's answer, or null for anything else (an HTML page, an
 * older server). */
export function remoteSource(body: unknown): string | null {
  if (typeof body !== "object" || body === null) return null;
  const source = (body as { source?: unknown }).source;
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
  readonly now: () => number;
  /** The fingerprint baked into this build; null in a store build. */
  readonly builtSource: string | null;
  /** The server's published fingerprint, or null when it can't be read (offline, no such
   * file, an HTML page). Only asked in a development build. */
  readonly fetchRemote: () => Promise<string | null>;
  /** The server's answer to the key check: its HTTP status, or null when it can't be
   * reached (nothing changes then). */
  readonly accessStatus: () => Promise<number | null>;
  /** Put "!" on the toolbar button, or take it off. */
  readonly setBadge: (text: string) => Promise<void>;
}

export class Freshness {
  private checking: Promise<Attention[]> | null = null;

  constructor(private readonly deps: FreshnessDeps) {}

  /** Look at the server (checks that overlap share one look), and show the result. */
  check(): Promise<Attention[]> {
    this.checking ??= this.look().finally(() => {
      this.checking = null;
    });
    return this.checking;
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
    if (status !== null) await local.set({ [REFUSED_KEY]: status === 401 || status === 403 });
    return this.show();
  }

  /** Work out what needs doing from what is kept, write it for the settings page and set
   * the toolbar mark. Also called when the ESPN leagues change. */
  async show(): Promise<Attention[]> {
    const { local, now, builtSource } = this.deps;
    const kept = await local.get([STALE_KEY, REFUSED_KEY, LEAGUES]);
    const lines: Attention[] = [];
    const diff = readDiff(kept[STALE_KEY]);
    if (
      builtSource !== null &&
      diff !== null &&
      diff.builtAs === builtSource &&
      now() - diff.since > OUT_OF_DATE_AFTER_MS
    ) {
      lines.push({
        kind: "out-of-date",
        text:
          `This copy is older than the server's (since ${weekday(diff.since)}). Your PC should ` +
          "have updated it: run the home setup command, then press Reload on chrome://extensions.",
      });
    }
    if (kept[REFUSED_KEY] === true) {
      lines.push({ kind: "sign-in", text: "Sign in again." });
    }
    for (const league of needVisit(kept[LEAGUES])) {
      lines.push({ kind: "league", text: `Open league ${league.leagueId} on ESPN once.` });
    }
    await local.set({ [ATTENTION_KEY]: lines });
    await this.deps.setBadge(lines.length > 0 ? "!" : "").catch(() => undefined);
    return lines;
  }
}

const LEAGUES = "espnBackgroundLeagues";

/** The kept ESPN leagues that stopped for a reason a visit ends. */
export function needVisit(raw: unknown): RememberedLeague[] {
  if (!Array.isArray(raw)) return [];
  const reasons = [AUTH_PROBLEM, GONE_PROBLEM, TEAM_PROBLEM];
  return (raw as RememberedLeague[]).filter(
    (league) => typeof league?.problem === "string" && reasons.includes(league.problem),
  );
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
export function fetchBuildId(server: Server, fetchFn: Fetch): Promise<string | null> {
  if (!server.ok) return Promise.resolve(null);
  return timed(async (signal) => {
    const reply = await fetchFn(`${server.url}${BUILD_ID_PATH}`, { signal });
    return reply.ok ? remoteSource(await reply.json()) : null;
  });
}

/** The status of the server's key check, or null when there is no key to check against a
 * server that wants one, or the server can't be reached. */
export function fetchAccessStatus(server: Server, fetchFn: Fetch): Promise<number | null> {
  if (!server.ok) return Promise.resolve(null);
  const headers: Record<string, string> =
    server.token === "" ? {} : { Authorization: `Bearer ${server.token}` };
  return timed(
    async (signal) => (await fetchFn(`${server.url}/api/v1/access`, { headers, signal })).status,
  );
}
