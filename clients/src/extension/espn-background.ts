/**
 * Keeps the ESPN leagues a person has opened up to date while no ESPN tab is open
 * (docs/WAIVERS.md, "Kept up to date by itself").
 *
 * A league page that was read and sent once is remembered (`espn-background-state.ts`:
 * league, season, team, when it was sent). From then on the worker reads it again by
 * itself, with the person's own ESPN login: with a host permission for ESPN's data
 * host, Chrome adds the cookies to the worker's request, so the worker never sees one
 * and nothing about the login is kept or sent anywhere. Reading is the same
 * `LeagueReader` a page uses (with the remembered team instead of the SWID lookup).
 *
 * Rules: only leagues the person opened, at most {@link MAX_LEAGUES}; one request at a
 * time, one league at a time; every {@link NORMAL_MS} (every {@link PEAK_MS} on game
 * days, Eastern time), the history once a day and for one league per wake; a league an
 * open tab sent lately is skipped; never while a draft page is open; each league only
 * for the season it was visited in; a 401, 403, missing league or missing team stops
 * that league until the next visit; other failures wait 30 minutes, then 1, 2, 4 hours;
 * signing out or the switch on the settings page stops everything. Without the permission
 * for ESPN's data host (the Web Store build, until asked: espn-access.ts) nothing is read
 * here, though visits are still remembered for when it is given.
 *
 * A draft that ends in a draft room is the exception to the rhythm ({@link
 * BackgroundLeagues.afterDraft}): the league is read at once, and while ESPN still shows
 * no rosters, again after each of {@link AFTER_DRAFT_MS}.
 */
import type { ReadReport } from "./espn-league";
import {
  AUTH_PROBLEM,
  ENABLED_KEY,
  GONE_PROBLEM,
  TEAM_PROBLEM,
  LEAGUES_KEY,
  afterVisit,
  readLeagues,
  STOPPED_BY_PERSON,
  seasonEnd,
  withLeague,
  type RememberedLeague,
} from "./espn-background-state";
import type { KeyValueStore } from "./settings";

export const BACKGROUND_ALARM = "ontheclock-espn-background";
/** The worker wakes this often to see what is due. */
export const WAKE_MINUTES = 5;
export const NORMAL_MS = 30 * 60_000;
export const PEAK_MS = 15 * 60_000;
export const HISTORY_MS = 24 * 3_600_000;
/** A finished league whose final could not be sent is tried again for this long. */
export const SEASON_OVER_RETRY_MS = 7 * 24 * 3_600_000;
export const BACKOFF_MS = [30 * 60_000, 3_600_000, 2 * 3_600_000, 4 * 3_600_000] as const;

/** How long to wait after the `fails`-th failure in a row: 30 minutes, then 1, 2, 4 hours. */
export function backoff(fails: number): number {
  return BACKOFF_MS[Math.min(Math.max(fails, 1), BACKOFF_MS.length) - 1] ?? 4 * 3_600_000;
}
/** A read holds a reload of the extension for at most this long. */
export const MAX_BUSY_MS = 3 * 60_000;
export { seasonEnd };
export const WAITS_KEY = "espnBackgroundWaits";
export const BUSY_KEY = "espnBackgroundBusyUntil";
export const AFTER_DRAFT_KEY = "espnBackgroundAfterDraft";
/** The one-off alarm for the next read after a draft. */
export const AFTER_DRAFT_ALARM = "ontheclock-espn-after-draft";
/** The waits between the reads after a draft, while ESPN shows no rosters yet. */
export const AFTER_DRAFT_MS = [60_000, 3 * 60_000, 10 * 60_000] as const;
/** How long a finished one is remembered: a second tab in the room reads nothing. */
export const AFTER_DRAFT_DONE_MS = 10 * 60_000;

/** Game days (Thursday, Saturday, Sunday, Monday), 9 AM to 9 PM Eastern. */
export function isPeak(now: number): boolean {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    weekday: "short",
    hour: "numeric",
    hourCycle: "h23",
  }).formatToParts(new Date(now));
  const day = parts.find((part) => part.type === "weekday")?.value ?? "";
  const hour = Number(parts.find((part) => part.type === "hour")?.value ?? "-1");
  return ["Thu", "Sat", "Sun", "Mon"].includes(day) && hour >= 9 && hour < 21;
}

interface Wait {
  readonly fails: number;
  readonly until: number;
  readonly historyUntil: number;
}
type Waits = Record<string, Wait>;

function readWaits(raw: unknown): Waits {
  if (typeof raw !== "object" || raw === null) return {};
  const out: Waits = {};
  for (const [id, value] of Object.entries(raw as Record<string, unknown>)) {
    const v = value as Partial<Record<keyof Wait, unknown>> | null;
    if (!/^\d{1,12}$/.test(id) || typeof v !== "object" || v === null) continue;
    out[id] = {
      fails: Number.isInteger(v.fails) ? (v.fails as number) : 0,
      until: typeof v.until === "number" ? v.until : 0,
      historyUntil: typeof v.historyUntil === "number" ? v.historyUntil : 0,
    };
  }
  return out;
}

/** A draft that just ended, kept in `chrome.storage.session` until its reads are done. */
interface AfterDraft {
  readonly season: number;
  readonly teamId: number;
  /** Reads made so far. */
  readonly step: number;
  /** When the next one is due, or when it was done. */
  readonly at: number;
  readonly done: boolean;
}
type AfterDrafts = Record<string, AfterDraft>;

function readAfterDrafts(raw: unknown, now: number): AfterDrafts {
  if (typeof raw !== "object" || raw === null) return {};
  const out: AfterDrafts = {};
  for (const [id, value] of Object.entries(raw as Record<string, unknown>)) {
    const v = value as Partial<Record<keyof AfterDraft, unknown>> | null;
    if (!/^\d{1,12}$/.test(id) || typeof v !== "object" || v === null) continue;
    const { season, teamId, step, at, done } = v;
    if (![season, teamId, step, at].every((n) => Number.isInteger(n))) continue;
    if (done === true && now - (at as number) >= AFTER_DRAFT_DONE_MS) continue;
    out[id] = {
      season: season as number,
      teamId: teamId as number,
      step: step as number,
      at: at as number,
      done: done === true,
    };
  }
  return out;
}

export interface BackgroundDeps {
  /** `chrome.storage.local`: the leagues and the switch (kept). */
  readonly local: KeyValueStore;
  /** `chrome.storage.session`: waits after failures and the "reading now" mark (lost
   * when the browser closes, kept while the worker sleeps). */
  readonly session: KeyValueStore;
  readonly now: () => number;
  /** Whether Chrome lets the worker ask ESPN (espn-access.ts). */
  readonly mayRead: () => Promise<boolean>;
  /** Signed in (or a key saved) with a server the extension may reach. */
  readonly signedIn: () => Promise<boolean>;
  /** A draft page is connected or open. */
  readonly draftOpen: () => Promise<boolean>;
  /** One read of a league, with its history or without it. Calls `progress()` before
   * each request to ESPN. Never throws. */
  readonly read: (league: RememberedLeague, withHistory: boolean) => Promise<ReadReport>;
  readonly log: (text: string) => void;
  /** Wake the worker at `when` (a stopped worker loses its own timers). */
  readonly alarm?: (when: number) => void;
}

export type WakeOutcome = "off" | "signed-out" | "draft" | "busy" | "done";

export class BackgroundLeagues {
  private running: Promise<WakeOutcome> | null = null;
  private writing: Promise<unknown> = Promise.resolve();

  constructor(private readonly deps: BackgroundDeps) {}

  /** Look at what is due and read it. Wakes that overlap share one run. */
  wake(): Promise<WakeOutcome> {
    this.running ??= this.run().finally(() => {
      this.running = null;
    });
    return this.running;
  }

  /** Whether a read is going on (or was cut off lately): holds back a reload. */
  async isBusy(): Promise<boolean> {
    if (this.running !== null) return true;
    const kept = await this.deps.session.get([BUSY_KEY]);
    const until = kept[BUSY_KEY];
    return typeof until === "number" && until > this.deps.now();
  }

  /** Called before each request to ESPN: an extension API call that also keeps the
   * worker from being stopped, and marks the read as going on. */
  async progress(): Promise<void> {
    await this.deps.session.set({ [BUSY_KEY]: this.deps.now() + MAX_BUSY_MS });
  }

  /** Called when a lineup change is over: takes back the mark of {@link progress}, unless a
   * read of ours is going on. */
  async rest(): Promise<void> {
    if (this.running === null) await this.deps.session.set({ [BUSY_KEY]: 0 });
  }

  async enabled(): Promise<boolean> {
    const kept = await this.deps.local.get([ENABLED_KEY]);
    return kept[ENABLED_KEY] !== false;
  }

  /** The switch is on and Chrome lets the worker ask ESPN. */
  private async reading(): Promise<boolean> {
    return (await this.enabled()) && (await this.deps.mayRead());
  }

  async leagues(): Promise<RememberedLeague[]> {
    return readLeagues((await this.deps.local.get([LEAGUES_KEY]))[LEAGUES_KEY]);
  }

  /** Change the kept list; changes run one after the other. */
  private update(
    change: (leagues: RememberedLeague[]) => RememberedLeague[],
    stillValid?: () => Promise<boolean>,
  ): Promise<RememberedLeague[]> {
    const next = this.writing.then(async () => {
      // Asked in turn, after every change queued before it (a clear included).
      if (stillValid !== undefined && !(await stillValid())) return this.leagues();
      const after = change(await this.leagues());
      await this.deps.local.set({ [LEAGUES_KEY]: after });
      return after;
    });
    this.writing = next.catch(() => undefined);
    return next;
  }

  /** A league page was read and the server took its waivers snapshot. Nothing is kept
   * while the switch is off. */
  async visited(
    visit: { leagueId: string; season: number; teamId: number },
    newVisit = true,
    stillValid?: () => Promise<boolean>,
  ): Promise<void> {
    if (!(await this.enabled())) return;
    await this.update(
      (leagues) => afterVisit(leagues, visit, this.deps.now(), newVisit),
      stillValid,
    );
    await this.clearWait(visit.leagueId);
  }

  /** A league page's history reached the server (a read from here need not repeat it). */
  async historySentFromTab(
    leagueId: string,
    season: number,
    stillValid?: () => Promise<boolean>,
  ): Promise<void> {
    // Only this season's history counts: a look at an older season sends that one too.
    await this.update(
      (leagues) =>
        leagues.some((entry) => entry.leagueId === leagueId && entry.season === season)
          ? withLeague(leagues, leagueId, { lastHistoryAt: this.deps.now() })
          : leagues,
      stillValid,
    );
  }

  /** A draft ended in this league's draft room: read it now rather than at the next
   * round. The league is kept only once a read finds the person's team in it, so a mock
   * draft's number is not. Nothing while the switch is off or nobody is signed in. */
  async afterDraft(leagueId: string, season: number, teamId: number): Promise<void> {
    await this.changeAfter(async (all) => {
      if (all[leagueId] !== undefined) return all;
      if (!(await this.enabled()) || !(await this.deps.signedIn())) return all;
      const entry = { season, teamId, step: 0, at: this.deps.now(), done: false };
      return { ...all, [leagueId]: entry };
    });
    await this.lookAgain();
  }

  /** No draft page has a draft going any more. The page's other link can still count as
   * drafting when the room says the draft is over, so a read after it waits for this. */
  async lookAgain(): Promise<void> {
    // A round already going may be past the drafts: let it end, then look.
    await this.running?.catch(() => undefined);
    await this.wake();
  }

  /** The draft goes on after all (a commissioner's undo): drop the waiting reads. */
  async draftResumed(leagueId: string): Promise<void> {
    await this.changeAfter((all) =>
      Object.fromEntries(Object.entries(all).filter(([id]) => id !== leagueId)),
    );
  }

  private async afterDrafts(): Promise<AfterDrafts> {
    const kept = await this.deps.session.get([AFTER_DRAFT_KEY]);
    return readAfterDrafts(kept[AFTER_DRAFT_KEY], this.deps.now());
  }

  /** Change the drafts waiting to be read, in turn with the other changes. */
  private changeAfter(
    change: (all: AfterDrafts) => AfterDrafts | Promise<AfterDrafts>,
  ): Promise<void> {
    const next = this.writing.then(async () => {
      const after = await change(await this.afterDrafts());
      await this.deps.session.set({ [AFTER_DRAFT_KEY]: after });
    });
    this.writing = next.catch(() => undefined);
    return next;
  }

  /** The reads that are due after a draft, or why the round stops here. */
  private async readDrafted(): Promise<WakeOutcome | null> {
    for (const [id, waiting] of Object.entries(await this.afterDrafts())) {
      if (waiting.done || waiting.at > this.deps.now()) continue;
      if (!(await this.reading())) return "off";
      if (!(await this.deps.signedIn())) return "signed-out";
      if (await this.deps.draftOpen()) return "draft";
      await this.readOneDrafted(id, waiting);
    }
    const next = Object.values(await this.afterDrafts())
      .filter((waiting) => !waiting.done)
      .map((waiting) => waiting.at);
    if (next.length > 0) this.deps.alarm?.(Math.min(...next));
    return null;
  }

  private async readOneDrafted(id: string, waiting: AfterDraft): Promise<void> {
    const { season, teamId } = waiting;
    const kept = (await this.leagues()).find((entry) => entry.leagueId === id);
    let settled = kept?.problem === STOPPED_BY_PERSON || (kept?.season ?? season) > season;
    if (!settled) {
      await this.progress();
      const league = { leagueId: id, season, teamId, lastSentAt: null, lastHistoryAt: null };
      const report = await this.deps.read({ ...league, problem: null }, false);
      this.deps.log(`ESPN league ${id} after its draft: ${report.text}`);
      // Undone or signed out while it was read.
      const still = async () => (await this.afterDrafts())[id] !== undefined;
      if (!(await still())) return;
      if (report.kind === "sent") {
        const visit = { leagueId: id, season, teamId };
        await this.update((all) => afterVisit(all, visit, this.deps.now(), false), still);
        await this.clearWait(id);
      }
      // Only a read that found no rosters, or failed, is worth asking again.
      settled = report.kind === "sent" ? report.empty !== true : report.kind !== "failed";
    }
    const wait = AFTER_DRAFT_MS[waiting.step];
    const done = settled || wait === undefined;
    const at = this.deps.now() + (done ? 0 : (wait ?? 0));
    await this.changeAfter((all) =>
      all[id] === undefined
        ? all
        : { ...all, [id]: { season, teamId, step: waiting.step + 1, at, done } },
    );
  }

  /** Forget everything (signing out). */
  async clear(): Promise<void> {
    await this.changeAfter(() => ({}));
    await this.update(() => []);
    await this.deps.session.set({ [WAITS_KEY]: {}, [BUSY_KEY]: 0 });
  }

  private async waits(): Promise<Waits> {
    return readWaits((await this.deps.session.get([WAITS_KEY]))[WAITS_KEY]);
  }

  private async setWait(leagueId: string, wait: Wait | null): Promise<void> {
    const others = Object.entries(await this.waits()).filter(([id]) => id !== leagueId);
    const waits = Object.fromEntries(wait === null ? others : [...others, [leagueId, wait]]);
    await this.deps.session.set({ [WAITS_KEY]: waits });
  }

  private clearWait(leagueId: string): Promise<void> {
    return this.setWait(leagueId, null);
  }

  private async run(): Promise<WakeOutcome> {
    if (!(await this.reading())) return "off";
    if (!(await this.deps.signedIn())) return "signed-out";
    if (await this.isBusyElsewhere()) return "busy";
    try {
      return await this.pass();
    } finally {
      await this.deps.session.set({ [BUSY_KEY]: 0 }).catch(() => undefined);
    }
  }

  /** A mark from a worker that was stopped mid-read, not yet run out. */
  private async isBusyElsewhere(): Promise<boolean> {
    const until = (await this.deps.session.get([BUSY_KEY]))[BUSY_KEY];
    return typeof until === "number" && until > this.deps.now();
  }

  private async pass(): Promise<WakeOutcome> {
    const stopped = await this.readDrafted();
    if (stopped !== null) return stopped;
    // A league still waited for after its draft has its own times.
    const waited = Object.entries(await this.afterDrafts()).filter(([, w]) => !w.done);
    const skip = new Set(waited.map(([id]) => id));
    let historyDone = false;
    // The newest visit first. Each league is looked up again just before it is read, so
    // a Stop, the switch or a sign-out during the wake ends it at the next league.
    const ids = [...(await this.leagues())].reverse().map((league) => league.leagueId);
    for (const id of ids) {
      if (skip.has(id)) continue;
      if (!(await this.reading())) return "off";
      if (!(await this.deps.signedIn())) return "signed-out";
      if (await this.deps.draftOpen()) return "draft";
      const league = (await this.leagues()).find((entry) => entry.leagueId === id);
      if (league === undefined || league.problem !== null) continue;
      const now = this.deps.now();
      if (now >= seasonEnd(league.season)) {
        await this.update((all) => withLeague(all, id, { problem: "Season over." }));
        continue;
      }
      const due = await this.dueFor(league, now, historyDone);
      if (due === null) continue;
      if (due === "history") historyDone = true;
      await this.progress();
      let askedHistory = due === "history";
      let report = await this.deps.read(league, askedHistory);
      if (report.deferred === true && !historyDone) {
        // A finished league: its final is this wake's history. Read it now.
        historyDone = true;
        askedHistory = true;
        await this.progress();
        report = await this.deps.read(league, true);
      }
      // A finished league left for the next wake (one history per wake): no change.
      if (report.deferred === true) continue;
      await this.finish(league, report, askedHistory);
    }
    return "done";
  }

  /** What is due for a league: "history" (with its waivers), "waivers", or null. */
  private async dueFor(
    league: RememberedLeague,
    now: number,
    historyDone: boolean,
  ): Promise<"history" | "waivers" | null> {
    const wait = (await this.waits())[league.leagueId];
    if ((wait?.until ?? 0) > now) return null;
    const interval = isPeak(now) ? PEAK_MS : NORMAL_MS;
    // The history is read together with the waivers, so only when those are due too:
    // never in the middle of the minutes after a tab sent the league.
    if (league.lastSentAt !== null && now - league.lastSentAt < interval) return null;
    const historyDue =
      !historyDone &&
      (league.lastHistoryAt === null || now - league.lastHistoryAt >= HISTORY_MS) &&
      (wait?.historyUntil ?? 0) <= now;
    return historyDue ? "history" : "waivers";
  }

  private async finish(
    league: RememberedLeague,
    report: ReadReport,
    askedHistory: boolean,
  ): Promise<void> {
    const id = league.leagueId;
    const now = this.deps.now();
    this.deps.log(`ESPN league ${id} in the background: ${report.text}`);
    if (report.kind === "sent") {
      await this.update((all) =>
        withLeague(all, id, {
          lastSentAt: now,
          ...(report.historySent ? { lastHistoryAt: now } : {}),
        }),
      );
      // The waivers went, the history didn't: ask again for it in an hour.
      const historyUntil = askedHistory && !report.historySent ? now + backoff(2) : 0;
      await this.setWait(id, historyUntil === 0 ? null : { fails: 0, until: 0, historyUntil });
      return;
    }
    const stop: Partial<Record<ReadReport["kind"], string>> = {
      auth: AUTH_PROBLEM,
      gone: GONE_PROBLEM,
      "team-gone": TEAM_PROBLEM,
    };
    if (report.kind === "season-over") {
      // The final's history went: done. If not, try again next round, but only for a
      // week after the league's last send (the server keeps a history for a week).
      if (!report.historySent && now - (league.lastSentAt ?? 0) < SEASON_OVER_RETRY_MS) {
        const fails = ((await this.waits())[id]?.fails ?? 0) + 1;
        await this.setWait(id, { fails, until: now + backoff(fails), historyUntil: 0 });
        return;
      }
      stop["season-over"] = "Season over.";
    }
    const problem = stop[report.kind];
    if (problem !== undefined) {
      await this.update((all) => withLeague(all, id, { problem }));
      await this.clearWait(id);
      return;
    }
    const fails = ((await this.waits())[id]?.fails ?? 0) + 1;
    const wait = backoff(fails);
    await this.setWait(id, { fails, until: now + wait, historyUntil: 0 });
  }
}
