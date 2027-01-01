/**
 * The background worker's logic, without `chrome`: for each draft page that
 * connects, one live channel to the server, passed on to that page.
 *
 * A page can only ask for seven things (see `protocol.ts`); everything else it sends
 * is ignored. One page gets one channel; when the page goes, the channel is closed.
 * The person's word on who makes a team's picks goes to the server from here too,
 * so the token never reaches the page.
 */
import type { AuctionOption } from "../core/api.gen";
import { findPast } from "../core/find-past";
import { ChannelClient, type ChannelOptions, type ChannelStatus } from "../core/channel";
import { originOf } from "../core/diagnostics";
import type { Hello } from "../core/messages";
import { sayPresence, type FetchLike, type PresenceResult } from "../core/presence";
import { BidFeeder } from "./bid-feeder";
import { SleeperFeeder, type FeedDeps } from "../core/sleeper-feed";
import { saveTag } from "../core/save-tag";
import { fetchTags, type TagsFetch } from "../core/tags";
import { loadByes } from "../core/byes";
import { readToWorker, type ToPage, type ToWorker } from "./protocol";
import { serverFor, type ServerSettings } from "./settings";

/** The part of a `chrome.runtime.Port` that is used. */
export interface PagePort {
  postMessage(message: ToPage): void;
  disconnect(): void;
}

export interface ClientLike {
  start(): void;
  retry(): void;
  stop(): void;
  pickSeen(): boolean;
  online(): void;
  offline(): void;
}

export interface RelayDeps {
  readonly loadSettings: () => Promise<ServerSettings>;
  readonly openSettings: () => void;
  /** Opens the Practice page in a new tab, going on by hand from a followed draft. */
  readonly openPractice?: (draftId: string, slot: number) => void;
  /** Sends a fault of the panel, or a shared picture, on to the server. */
  readonly tell?: (message: Extract<ToWorker, { kind: "pageError" | "shared" }>) => void;
  readonly createClient?: (options: ChannelOptions) => ClientLike;
  readonly log?: (text: string) => void;
  /** A page's draft ended (true), or goes on after all. */
  readonly over?: (port: PagePort, over: boolean) => void;
  /** For the person's word on a team (`presence`); without it the word is refused. */
  readonly fetch?: FetchLike;
  /** For handing a Sleeper draft's picks to the server (see `sleeper-feed.ts`): reads
   * them from Sleeper in this browser. Without it the server reads Sleeper itself. */
  readonly feed?: Pick<FeedDeps, "fetch" | "setTimeout" | "clearTimeout" | "now">;
  /** For the person's prep-board tags (badges in the panel); without it, none. */
  readonly fetchTags?: TagsFetch;
}

/** How long the panel's channel waits for the first hand-over to the server, so the
 * server knows the draft is fed before it first hears of it. */
export const PRIME_WAIT_MS = 4_000;

/** Pages served at once. A person has a draft open in a tab or two; this is only a
 * bound on what a misbehaving page could make the worker hold. */
export const MAX_PAGES = 8;
export const PLAYERS_PER_REPORT = 150;
export const OPTIONS_PER_ADVICE = 40;

interface Served {
  client: ClientLike | null;
  feeder: SleeperFeeder | null;
  /** Makes (and starts) a new feeder for the draft being watched, when it is one the
   * extension feeds: the feeder lives as long as the channel does (see `follow`). */
  refeed: (() => SleeperFeeder) | null;
  watching: { draftId: string; slot: number | null } | null;
  /** Counts `watch` requests, so a slow settings read for an old one is dropped. */
  generation: number;
  /** It asked for the bye weeks and has not been sent them. */
  wantsByes?: boolean;
}

export class DraftRelay {
  private readonly pages = new Map<PagePort, Served>();

  constructor(private readonly deps: RelayDeps) {}

  get size(): number {
    return this.pages.size;
  }

  /** A draft page connected. */
  connected(port: PagePort): void {
    if (this.pages.size >= MAX_PAGES) {
      port.disconnect();
      return;
    }
    this.pages.set(port, {
      client: null,
      feeder: null,
      refeed: null,
      watching: null,
      generation: 0,
    });
  }

  /** A draft page went away (closed, navigated, or the extension reloaded). */
  disconnected(port: PagePort): void {
    const served = this.pages.get(port);
    this.pages.delete(port);
    served?.client?.stop();
    served?.feeder?.stop();
  }

  /** The server settings changed: every page starts over with the new ones. */
  settingsChanged(): void {
    for (const [port, served] of this.pages) {
      if (served.watching !== null) void this.watch(port, served, served.watching);
      if (served.wantsByes) void this.byes(port, served);
    }
  }

  received(port: PagePort, raw: unknown): void {
    const served = this.pages.get(port);
    if (served === undefined) return;
    const message = readToWorker(raw);
    if (message === null) return;
    if (this.passedOn(served, message)) return;
    switch (message.kind) {
      case "byes":
        void this.byes(port, served);
        return;
      case "presence":
        void this.presence(port, served, message);
        return;
      case "find":
        void this.find(port, served, message);
        return;
      case "saveTag":
        void this.saveTag(port, served, message);
        return;
      case "openSettings":
        this.deps.openSettings();
        return;
      case "openPractice":
        this.deps.openPractice?.(message.draftId, message.slot);
        return;
      case "retry":
        if (served.client !== null) served.client.retry();
        else if (served.watching !== null) void this.watch(port, served, served.watching);
        return;
      case "watch":
        this.watchAsked(port, served, message);
        return;
    }
  }

  /** What goes straight to the channel (or to nothing): pings, the draft page's pick
   * hints, and the browser's word that the network is back or gone. True if it was one. */
  private passedOn(served: Served, message: ToWorker): boolean {
    switch (message.kind) {
      case "ping":
        return true;
      case "pickSeen":
        served.client?.pickSeen();
        served.feeder?.pickSeen();
        return true;
      case "blockSeen":
        // The feeder only: the server takes no hints in an auction, by design.
        served.feeder?.blockSeen();
        return true;
      case "draftSeen":
        // The feeder only: the server reads Sleeper itself when the fed draft differs.
        served.feeder?.draftSeen();
        return true;
      case "online":
        served.client?.online();
        return true;
      case "offline":
        served.client?.offline();
        return true;
      default:
        return this.told(message);
    }
  }

  /** A fault of the panel, or a shared picture: on to the server. True if it was one. */
  private told(message: ToWorker): boolean {
    if (message.kind !== "pageError" && message.kind !== "shared") return false;
    this.deps.tell?.(message);
    return true;
  }

  /** Read the person's tags once per watch and pass them on; nothing on a failure. */
  private async tags(
    port: PagePort,
    served: Served,
    generation: number,
    baseUrl: string,
    token: string,
  ): Promise<void> {
    if (this.deps.fetchTags === undefined) return;
    const tags = await fetchTags(this.deps.fetchTags, baseUrl, token);
    if (tags === null || this.pages.get(port) !== served || served.generation !== generation)
      return;
    this.send(port, { kind: "tags", tags });
  }

  /** The bye weeks for the page that asked; nothing when they can't be had. */
  private async byes(port: PagePort, served: Served): Promise<void> {
    if (this.deps.fetchTags === undefined) return;
    served.wantsByes = true;
    const settings = await this.deps.loadSettings().catch(() => null);
    if (settings === null) return;
    const checked = serverFor(settings);
    if (!checked.ok) return;
    const list = await loadByes(this.deps.fetchTags, checked.url, settings.token);
    if (list === null || this.pages.get(port) !== served) return;
    served.wantsByes = false;
    this.send(port, { kind: "byes", list });
  }

  private watchAsked(
    port: PagePort,
    served: Served,
    message: Extract<ToWorker, { kind: "watch" }>,
  ): void {
    const same =
      served.watching !== null &&
      served.watching.draftId === message.draftId &&
      served.watching.slot === message.slot;
    if (same && served.client !== null) return;
    void this.watch(port, served, { draftId: message.draftId, slot: message.slot });
  }

  private async watch(
    port: PagePort,
    served: Served,
    watching: { draftId: string; slot: number | null },
  ): Promise<void> {
    // A new generation first: the old channel's last word as it stops ("stopped") is
    // about the draft or team the page has left, and must not reach it.
    served.generation += 1;
    const generation = served.generation;
    served.client?.stop();
    served.client = null;
    served.feeder?.stop();
    served.feeder = null;
    served.refeed = null;
    served.watching = watching;
    let settings: ServerSettings;
    try {
      settings = await this.deps.loadSettings();
    } catch {
      // Unless the page has moved on meanwhile: a newer request speaks for it.
      if (this.pages.get(port) === served && served.generation === generation)
        this.unconfigured(port, "The saved settings could not be read.");
      return;
    }
    // The page may have gone, or asked for something else, while we were reading.
    if (this.pages.get(port) !== served || served.generation !== generation) return;
    const checked = serverFor(settings);
    if (!checked.ok) {
      this.unconfigured(port, checked.problem);
      return;
    }
    void this.tags(port, served, generation, checked.url, settings.token);
    const tell = (feed: string): void => {
      if (this.pages.get(port) === served && served.generation === generation)
        this.send(port, { kind: "facts", facts: { server: originOf(checked.url), feed } });
    };
    const feeder = await this.feedFirst(served, watching.draftId, settings, checked.url, tell);
    // Again: the page may have gone, or asked for something else, meanwhile.
    if (this.pages.get(port) !== served || served.generation !== generation) {
      feeder?.stop();
      return;
    }
    served.feeder = feeder;
    if (feeder !== null) served.refeed = this.refeeder(settings, checked.url, feeder.draftId, tell);
    const opened = this.open(port, served, generation, {
      baseUrl: checked.url,
      draftId: watching.draftId,
      hello: helloFor(settings.token, watching.slot),
    });
    if (opened) tell(feeder === null ? "not used" : feeder.state);
  }

  /** Open the page's channel (generation `generation`), passing on what it says.
   * False (and the page told why) when it could not be set up. */
  private open(
    port: PagePort,
    served: Served,
    generation: number,
    where: Pick<ChannelOptions, "baseUrl" | "draftId" | "hello">,
  ): boolean {
    const options: ChannelOptions = {
      ...where,
      onStatus: (status) => {
        if (served.generation !== generation) return;
        this.follow(port, served, status);
        this.send(port, { kind: "status", status });
      },
      onMessage: (message) => {
        if (served.generation === generation) this.send(port, { kind: "message", message });
      },
      onProblem: (problem) => this.deps.log?.(problem),
    };
    try {
      const create = this.deps.createClient ?? ((o: ChannelOptions) => new ChannelClient(o));
      served.client = create(options);
      served.client.start();
      return true;
    } catch (error) {
      served.client = null;
      const why = error instanceof Error ? error.message : "The connection could not be set up.";
      this.unconfigured(port, why);
      return false;
    }
  }

  /** Keep the Sleeper feeder in step with the channel. A channel that stopped (the
   * draft is over, the key was refused, it gave up) is the panel's end for this draft
   * until the person asks again, so the feeder stops too: left running, it read Sleeper
   * and posted to the server every few seconds for as long as the tab stayed open. When
   * the channel starts again (Retry, the network back), so does a new feeder. */
  private follow(port: PagePort, served: Served, status: ChannelStatus): void {
    if (status.phase === "stopped") {
      served.feeder?.stop();
      served.feeder = null;
      if (status.reason === "finished") this.deps.over?.(port, true);
      return;
    }
    if (status.phase === "connecting") this.deps.over?.(port, false);
    if (
      status.phase === "connecting" &&
      served.feeder === null &&
      served.refeed !== null &&
      this.pages.get(port) === served
    ) {
      served.feeder = served.refeed();
    }
  }

  /** Makes a new, started feeder for a draft the extension feeds (see `follow`). */
  private refeeder(
    settings: ServerSettings,
    baseUrl: string,
    draftId: string,
    tell: (feed: string) => void,
  ): (() => SleeperFeeder) | null {
    const feed = this.feedDeps(settings, baseUrl);
    if (feed === null) return null;
    return () => {
      const feeder = new BidFeeder(feed, draftId, tell);
      void feeder.prime();
      feeder.start();
      return feeder;
    };
  }

  private feedDeps(settings: ServerSettings, baseUrl: string): FeedDeps | null {
    const feed = this.deps.feed;
    return feed === undefined ? null : { ...feed, baseUrl, token: settings.token };
  }

  /** Start handing the draft's picks to the server, and wait (a moment) for the first
   * to arrive: the server then knows the draft is fed before the channel names it. The
   * draft is followed either way; this only spares the server its own Sleeper calls. */
  private async feedFirst(
    served: Served,
    draftId: string,
    settings: ServerSettings,
    baseUrl: string,
    tell: (feed: string) => void,
  ): Promise<SleeperFeeder | null> {
    const feed = this.feedDeps(settings, baseUrl);
    if (feed === null || !/^\d{1,25}$/.test(draftId)) return null;
    const feeder = new BidFeeder(feed, draftId, tell);
    // Known from its first read on, so changed settings stop it at once.
    served.feeder = feeder;
    let timer: unknown;
    const late = new Promise<void>((resolve) => {
      timer = feed.setTimeout(resolve, PRIME_WAIT_MS);
    });
    try {
      await Promise.race([feeder.prime(), late]);
    } catch {
      // Not fed: the server reads the draft itself.
    } finally {
      feed.clearTimeout(timer);
    }
    feeder.start();
    return feeder;
  }

  /** Send the person's word on a team to the server, for the draft the page watches,
   * and tell the page what came of it (unless it has moved on to another draft or team
   * meanwhile: its panel has started over, and the answer is about the old one). */
  private async presence(
    port: PagePort,
    served: Served,
    message: Extract<ToWorker, { kind: "presence" }>,
  ): Promise<void> {
    const generation = served.generation;
    const result = await this.sendPresence(served, message);
    if (this.pages.get(port) !== served || served.generation !== generation) return;
    this.send(port, { kind: "presence", result });
  }

  private async sendPresence(
    served: Served,
    message: Extract<ToWorker, { kind: "presence" }>,
  ): Promise<PresenceResult> {
    const fetch = this.deps.fetch;
    const watching = served.watching;
    if (fetch === undefined || watching === null) {
      return { ok: false, detail: "No draft is being followed yet." };
    }
    let settings: ServerSettings;
    try {
      settings = await this.deps.loadSettings();
    } catch {
      return { ok: false, detail: "The saved settings could not be read." };
    }
    const checked = serverFor(settings);
    if (!checked.ok) return { ok: false, detail: checked.problem };
    const deps = {
      fetch,
      baseUrl: checked.url,
      token: settings.token,
      setTimeout: (callback: () => void, ms: number): unknown => setTimeout(callback, ms),
      clearTimeout: (handle: unknown) => clearTimeout(handle as ReturnType<typeof setTimeout>),
    };
    return sayPresence(deps, watching.draftId, message.slot, message.presence);
  }

  /** A name looked up past the sheet's first players, in the draft this page watches. */
  private async find(
    port: PagePort,
    served: Served,
    message: Extract<ToWorker, { kind: "find" }>,
  ): Promise<void> {
    const rows = await this.found(served, message);
    if (this.pages.get(port) === served) {
      this.send(port, { kind: "found", ask: message.ask, rows });
    }
  }

  private async found(
    served: Served,
    message: Extract<ToWorker, { kind: "find" }>,
  ): Promise<readonly AuctionOption[] | null> {
    const fetchFn = this.deps.fetchTags;
    const watching = served.watching;
    if (fetchFn === undefined || watching === null) return null;
    let settings: ServerSettings;
    try {
      settings = await this.deps.loadSettings();
    } catch {
      return null;
    }
    const checked = serverFor(settings);
    if (!checked.ok) return null;
    const { slot, name } = message;
    return findPast(fetchFn, checked.url, settings.token, watching.draftId, slot, name);
  }

  /** The star in the panel: save the tag with the person's key, and say how it went. The
   * answer is always sent, so the star never waits for nothing. */
  private async saveTag(
    port: PagePort,
    served: Served,
    message: Extract<ToWorker, { kind: "saveTag" }>,
  ): Promise<void> {
    const ok = await this.tagSaved(message);
    if (this.pages.get(port) === served) {
      this.send(port, { kind: "tagSaved", ask: message.ask, ok });
    }
  }

  private async tagSaved(message: Extract<ToWorker, { kind: "saveTag" }>): Promise<boolean> {
    const fetchFn = this.deps.fetchTags;
    if (fetchFn === undefined) return false;
    try {
      const settings = await this.deps.loadSettings();
      const checked = serverFor(settings);
      return checked.ok && (await saveTag(fetchFn, checked.url, settings.token, message.tag));
    } catch {
      return false;
    }
  }

  private unconfigured(port: PagePort, why: string): void {
    const status = { phase: "stopped", reason: "unconfigured", detail: why } as const;
    this.send(port, { kind: "status", status });
  }

  private send(port: PagePort, message: ToPage): void {
    if (!this.pages.has(port)) return;
    try {
      port.postMessage(message);
    } catch {
      // The page went away between our check and the send.
      this.disconnected(port);
    }
  }
}

/** What the channel says first: the board for anyone, the team's report and advice
 * once the person has said which team is theirs. */
function helloFor(token: string, slot: number | null): Hello {
  return slot === null
    ? { token, report: true }
    : {
        token,
        slot,
        top: PLAYERS_PER_REPORT,
        advice: true,
        adviceTop: OPTIONS_PER_ADVICE,
        report: true,
      };
}
