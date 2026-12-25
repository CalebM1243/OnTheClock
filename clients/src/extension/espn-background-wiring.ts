/**
 * The small decisions the worker (`background.ts`) makes around `BackgroundLeagues`,
 * kept here with their dependencies passed in so they can be tested without `chrome`.
 */
import { DEFAULT_SERVER_URL } from "./settings";
import type { BackgroundLeagues } from "./espn-background";
import {
  HISTORY_SENT,
  LeagueReader,
  WAIVERS_SENT,
  type PostFetch,
  sendSnapshot,
  type SnapshotMessage,
} from "./espn-league";
import type { RememberedLeague } from "./espn-background-state";
import { BACKGROUND_ALARM, WAKE_MINUTES } from "./espn-background";
import type { ReadReport } from "./espn-league";

/** Create the wake-up alarm only when it isn't there: creating an alarm again starts its
 * period over, and a development build's worker restarts every half minute, so an alarm
 * created at each start would never ring. */
export async function ensureAlarm(alarms: {
  get: (name: string) => Promise<unknown>;
  create: (name: string, info: { periodInMinutes: number }) => unknown;
}): Promise<boolean> {
  if ((await alarms.get(BACKGROUND_ALARM)) !== undefined) return false;
  await alarms.create(BACKGROUND_ALARM, { periodInMinutes: WAKE_MINUTES });
  return true;
}

function normalised(key: string, value: unknown): string {
  const text = typeof value === "string" ? value.trim() : "";
  return key === "serverUrl" && text === "" ? DEFAULT_SERVER_URL : text;
}

/** A change in `chrome.storage` that ends the leagues: signing out (the token emptied), or
 * a different key or server saved over the old one. The first sign-in (nothing before),
 * the same values saved again, and an unset server address becoming the default one change
 * nothing. The leagues belong to the sign-in they were opened under. */
export function onStorageChange(
  changes: Record<string, { oldValue?: unknown; newValue?: unknown }>,
  area: string,
  background: Pick<BackgroundLeagues, "clear">,
): boolean {
  if (area !== "local") return false;
  const emptied = "token" in changes && !changes.token?.newValue;
  const replaced = ["token", "serverUrl"].some((key) => {
    const change = changes[key];
    if (change === undefined) return false;
    const before = normalised(key, change.oldValue);
    const after = normalised(key, change.newValue);
    return before !== "" && after !== "" && before !== after;
  });
  if (!emptied && !replaced) return false;
  void background.clear();
  return true;
}

/** Whether the saved server and key are still the ones a send was made with (a sign-out
 * or a new key meanwhile means the league isn't kept). `used` is null when the settings
 * could not be read for the send. */
export async function sameSignIn(
  used: { serverUrl: string; token: string } | null,
  load: () => Promise<{ serverUrl: string; token: string }>,
): Promise<boolean> {
  if (used === null) return false;
  try {
    const now = await load();
    return now.serverUrl === used.serverUrl && now.token === used.token;
  } catch {
    return false;
  }
}

/** A league page's send reached the server (or not): keep the league for the background
 * reads only when the server took its waivers. */
export async function rememberFromSend(
  background: Pick<BackgroundLeagues, "visited" | "historySentFromTab">,
  message: SnapshotMessage,
  result: string,
  stillValid?: () => Promise<boolean>,
): Promise<void> {
  const route = message.route ?? "waivers";
  if (route === "transactions" && result === HISTORY_SENT) {
    const { season } = message.snapshot as { season?: unknown };
    if (Number.isInteger(season))
      await background.historySentFromTab(message.leagueId, season as number, stillValid);
    return;
  }
  if (route !== "waivers" || result !== WAIVERS_SENT) return;
  const { season, teamId } = message.snapshot as { season?: unknown; teamId?: unknown };
  if (!Number.isInteger(season) || !Number.isInteger(teamId)) return;
  await background.visited(
    { leagueId: message.leagueId, season: season as number, teamId: teamId as number },
    message.visit === true,
    stillValid,
  );
}

/** The draft pages connected now, and which of their drafts are over. A page whose
 * draft ended stays connected, and must not hold back the background reads. */
export class DraftPages<P> {
  private readonly pages = new Set<P>();
  private readonly ended = new Set<P>();

  add(page: P): void {
    this.pages.add(page);
  }

  delete(page: P): void {
    this.pages.delete(page);
    this.ended.delete(page);
  }

  over(page: P, over: boolean): void {
    if (over && this.pages.has(page)) this.ended.add(page);
    else this.ended.delete(page);
  }

  get size(): number {
    return this.pages.size;
  }

  /** Whether any connected page has a draft still going (live, paused or unknown). */
  get drafting(): boolean {
    return this.pages.size > this.ended.size;
  }
}

/** Whether a development build must hold off reloading itself: a draft page, or a read
 * of an ESPN league in the background (for 3 minutes at most). */
export async function reloadBusy(
  links: number,
  tabs: () => Promise<readonly unknown[]>,
  background: Pick<BackgroundLeagues, "isBusy">,
): Promise<boolean> {
  return links > 0 || (await tabs()).length > 0 || (await background.isBusy());
}

export interface ReadWiring {
  readonly server: () => Promise<
    { ok: true; url: string; token: string } | { ok: false; problem: string }
  >;
  /** Before each request to ESPN (see `BackgroundLeagues.progress`). */
  readonly progress: () => Promise<void>;
  readonly espnFetch: (
    url: string,
    init: { credentials: "include"; headers: Record<string, string>; signal: AbortSignal },
  ) => Promise<{ ok: boolean; status: number; json(): Promise<unknown> }>;
  readonly post: PostFetch;
}

/** One background read of a league with the shared reader. */
export async function readInBackground(
  wiring: ReadWiring,
  league: RememberedLeague,
  withHistory: boolean,
): Promise<ReadReport> {
  const server = await wiring.server();
  return new LeagueReader({
    href: () => "",
    cookies: () => "",
    fetch: async (url, init) => {
      await wiring.progress();
      return wiring.espnFetch(url, init);
    },
    send: (message: SnapshotMessage) => sendSnapshot(server, message, wiring.post),
    setTimeout: (callback, ms) => setTimeout(callback, ms),
    clearTimeout: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
    setInterval: () => undefined,
    now: () => Date.now(),
    history: withHistory,
    knownTeam: league.teamId,
  }).readNow({ leagueId: league.leagueId, season: league.season });
}
