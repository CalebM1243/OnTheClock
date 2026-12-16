/**
 * The background worker's logic, without `chrome`: for each draft page that
 * connects, one live channel to the server, passed on to that page.
 *
 * A page can only ask for seven things (see `protocol.ts`); everything else it sends
 * is ignored. One page gets one channel; when the page goes, the channel is closed.
 * The person's word on who makes a team's picks goes to the server from here too,
 * so the token never reaches the page.
 */
import { ChannelClient, type ChannelOptions } from "../core/channel";
import { originOf } from "../core/diagnostics";
import type { Hello } from "../core/messages";
import { sayPresence, type FetchLike, type PresenceResult } from "../core/presence";
import { SleeperFeeder, type FeedDeps } from "../core/sleeper-feed";
import { fetchTags, type TagsFetch } from "../core/tags";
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
}

export interface RelayDeps {
  readonly loadSettings: () => Promise<ServerSettings>;
  readonly openSettings: () => void;
  readonly createClient?: (options: ChannelOptions) => ClientLike;
  readonly log?: (text: string) => void;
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
  watching: { draftId: string; slot: number | null } | null;
  /** Counts `watch` requests, so a slow settings read for an old one is dropped. */
  generation: number;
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
    this.pages.set(port, { client: null, feeder: null, watching: null, generation: 0 });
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
    }
  }

  received(port: PagePort, raw: unknown): void {
    const served = this.pages.get(port);
    if (served === undefined) return;
    const message = readToWorker(raw);
    if (message === null) return;
    switch (message.kind) {
      case "ping":
        return;
      case "pickSeen":
        served.client?.pickSeen();
        served.feeder?.pickSeen();
        return;
      case "online":
        served.client?.online();
        return;
      case "presence":
        void this.presence(port, served, message);
        return;
      case "openSettings":
        this.deps.openSettings();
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
    served.client?.stop();
    served.client = null;
    served.feeder?.stop();
    served.feeder = null;
    served.watching = watching;
    served.generation += 1;
    const generation = served.generation;
    let settings: ServerSettings;
    try {
      settings = await this.deps.loadSettings();
    } catch {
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
    const feeder = await this.feedFirst(watching.draftId, settings, checked.url, tell);
    // Again: the page may have gone, or asked for something else, meanwhile.
    if (this.pages.get(port) !== served || served.generation !== generation) {
      feeder?.stop();
      return;
    }
    served.feeder = feeder;
    const hello: Hello =
      watching.slot === null
        ? { token: settings.token, report: true }
        : {
            token: settings.token,
            slot: watching.slot,
            top: PLAYERS_PER_REPORT,
            advice: true,
            adviceTop: OPTIONS_PER_ADVICE,
            report: true,
          };
    const options: ChannelOptions = {
      baseUrl: checked.url,
      draftId: watching.draftId,
      hello,
      onStatus: (status) => {
        if (served.generation === generation) this.send(port, { kind: "status", status });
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
      tell(feeder === null ? "not used" : feeder.state);
    } catch (error) {
      served.client = null;
      const why = error instanceof Error ? error.message : "The connection could not be set up.";
      this.unconfigured(port, why);
    }
  }

  /** Start handing the draft's picks to the server, and wait (a moment) for the first
   * to arrive: the server then knows the draft is fed before the channel names it. The
   * draft is followed either way; this only spares the server its own Sleeper calls. */
  private async feedFirst(
    draftId: string,
    settings: ServerSettings,
    baseUrl: string,
    tell: (feed: string) => void,
  ): Promise<SleeperFeeder | null> {
    const feed = this.deps.feed;
    if (feed === undefined || !/^\d{1,25}$/.test(draftId)) return null;
    const feeder = new SleeperFeeder({ ...feed, baseUrl, token: settings.token }, draftId, tell);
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
