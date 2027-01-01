/**
 * The overlay on a draft page: finds the draft in the page's address, puts the panel
 * in a shadow root on top of the page, and keeps it fed through a port to the
 * background worker.
 *
 * It reads one thing from the page (its address) and writes one element to it (the
 * panel's host). It never touches the page's own elements, cookies or requests. On
 * Sleeper it is also told what the page's own socket says (see `sleeper-tap.ts`), and
 * reads the draft once from Sleeper's public API for an auction's block.
 * Everything it depends on is passed in, so the tests run it without a browser
 * extension around it.
 */
import type { LookPast } from "../core/find-past";
import { LookPastContext } from "../ui/FurtherDown";
import { Finds } from "./finds";
import { Saves } from "./saves";
import { tagsById, type PlayerTag } from "../core/tags";
import { render } from "preact";

import type { Presence } from "../core/api.gen";
import { blockFromDraft, type BlockNews } from "../core/auction-block";
import type { ChannelStatus } from "../core/channel";
import type { ChannelMessage } from "../core/messages";
import { buildDiagnostics, type WorkerFacts } from "../core/diagnostics";
import type { PresenceResult } from "../core/presence";
import { setOutbox, watchStrays } from "../core/reports";
import { draftIdFromUrl } from "../core/sleeper";
import { DraftStore } from "../core/state";
import { LivePanel } from "../ui/LivePanel";
import { ByesContext } from "../ui/MyTeam";
import { PictureAddressesContext, type PictureAddresses } from "../ui/PlayerPic";
import type { ByeList } from "../core/byes";
import type { SaveTag } from "../ui/useStars";
import { PanelGuard } from "../ui/PanelGuard";
import { PANEL_CSS } from "../ui/styles";
import { DOCK_STYLE_ID, dockPlace, dockedHostCss, pageCss, type DockSpec } from "./dock";
import { RoomPieces } from "./room-pieces";
import { ROOM_CSS } from "./room.styles";
import type { ToPage, ToWorker } from "./protocol";
import {
  forgetSlot,
  loadPanelMemory,
  rememberCollapsed,
  rememberSlot,
  type KeyValueStore,
  type PanelThemeChoice,
} from "./settings";
import { checkSeat } from "../core/seat-follow";

/** The part of a `chrome.runtime.Port` that is used. */
export interface WorkerPort {
  postMessage(message: ToWorker): void;
  disconnect(): void;
  onMessage(listener: (message: unknown) => void): void;
  onDisconnect(listener: () => void): void;
}

export { draftIdFromUrl };

const SLEEPER_ID = /^\d{1,25}$/;

export interface OverlayDeps {
  readonly document: Document;
  readonly href: () => string;
  /** Opens a port to the worker. Throws when the extension has been reloaded or
   * removed under this page ("context invalidated"). */
  readonly connect: () => WorkerPort;
  readonly storage: KeyValueStore;
  readonly setInterval: (callback: () => void, ms: number) => unknown;
  readonly clearInterval: (handle: unknown) => void;
  readonly setTimeout: (callback: () => void, ms: number) => unknown;
  readonly clearTimeout: (handle: unknown) => void;
  /** The draft to show, where the address alone doesn't say (ESPN: the feed the
   * extension started). Without it, the Sleeper draft in the page's address. */
  readonly draftId?: () => string | null;
  /** The server says another page of the same account took the draft over (ESPN: two
   * tabs, the newest leads): follow its feed from now on, without waiting for the
   * worker's own word, so the panel never shows a stopped draft in between. */
  readonly moved?: (feedId: string, slot: number | null) => void;
  /** Which draft room the page is in (ESPN: league, season and team from the
   * address). A feed that changes within one room is the same draft renewed: the
   * panel stays as it is. */
  readonly room?: () => string | null;
  /** Something to tell the person about where the board comes from (ESPN: a list
   * still being read). Looked at with the address, once a second. */
  readonly notice?: () => string | null;
  /** The person's team when nothing is remembered for the draft (ESPN: the team in
   * the draft room's address). */
  readonly defaultSlot?: (draftId: string) => number | null;
  /** Faces and logos for the panel, and bye weeks beside players (ESPN's room, #2810;
   * without it the panel shows letters and no byes, and asks for neither). */
  readonly pictures?: PictureAddresses;
  /** The person's own team's platform id (ESPN: from the draft room's address). Until
   * they choose a team themselves, the panel follows this one to whichever column the
   * live board puts it in: the order may only be set after the feed started. */
  readonly ownTeam?: () => string | null;
  /** Sleeper's draft, read once when the panel opens: an auction's block until the
   * page's socket next says something (it only sends changes). */
  readonly readDraft?: (draftId: string) => Promise<unknown>;
  /** The clock (epoch ms); `Date.now` unless a test sets it. */
  readonly now?: () => number;
  /** Make room on the page for the open panel instead of floating over it (ESPN:
   * its offer controls and pick list sit under the panel otherwise). */
  readonly dock?: DockSpec;
  /** For telling the server the panel broke (#1345): where the extension's own scripts
   * are, and which site's draft page this is. Left out: nothing is told. */
  readonly reports?: { readonly base: string; readonly site: "espn" | "sleeper" };
  /** The panel is about to be drawn (the page's own scripts fetch its heading font). */
  readonly onMount?: () => void;
  /** The extension's version, for the diagnostics text. */
  readonly build?: string;
  /** Puts text on the clipboard; true when it worked. Default: the page's clipboard. */
  readonly copy?: (text: string) => Promise<boolean>;
}

export const HOST_ID = "ontheclock-overlay";
const URL_CHECK_MS = 1_000;
const PING_MS = 20_000;
/** How long a renewed feed may say nothing before the panel says it is reconnecting. */
export const RENEW_WAIT_MS = 10_000;
const RECONNECT_START_MS = 1_000;
const RECONNECT_MAX_MS = 30_000;
/** Tries to reach the worker in a row before the panel says it is offline. */
export const MAX_PORT_FAILURES = 10;

const HOST_CSS_OPEN =
  "all: initial; color-scheme: light dark; position: fixed; top: 12px; right: 12px; bottom: 12px; width: 400px; max-width: calc(100vw - 24px); z-index: 2147483000; border-radius: 16px; overflow: hidden; border: 1px solid light-dark(#e8dac5, #443229); box-shadow: 0 24px 60px rgba(0,0,0,0.55); display: block;";
const HOST_CSS_FOLDED =
  "all: initial; color-scheme: light dark; position: fixed; right: 16px; bottom: 16px; z-index: 2147483000; display: block;";

export class Overlay {
  private readonly store = new DraftStore();
  private readonly finds = new Finds();
  private readonly saves = new Saves();
  /** The same function for the panel's whole life, so its stars keep their state. */
  private readonly saveTag: SaveTag = (tag) =>
    this.saves.ask((ask) => {
      if (this.port === null) return false;
      this.say({ kind: "saveTag", ask, tag });
      return this.port !== null; // gone while sending: nobody will answer
    });
  private looker: { readonly key: string; readonly look: LookPast } | null = null;
  private draftId: string | null = null;
  private notice: string | null = null;
  private slot: number | null = null;
  /** The manager in `slot` on the board (null: not seen yet). The team is theirs, so
   * when the draft order changes the panel follows them to their new column. */
  private managerId: string | null = null;
  /** Said once when the order changed under the person's team. */
  private seatNotice: string | null = null;
  /** The person picked another team (now or before): the board no longer moves it. */
  private chosen = false;
  /** A choice made while the person's own column wasn't known: the first board that
   * knows it says whether that was their own team. */
  private unsettled = false;
  /** The column of the person's own team on the latest board that placed it. */
  private ownColumn: number | null = null;
  private collapsed = false;
  private hidden = false;
  private stopFaults: (() => void) | null = null;
  private untold: ToWorker | null = null;
  private theme: PanelThemeChoice = "device";
  private host: HTMLElement | null = null;
  private root: ShadowRoot | null = null;
  private port: WorkerPort | null = null;
  private urlTimer: unknown = null;
  private pingTimer: unknown = null;
  private reconnectTimer: unknown = null;
  private renewTimer: unknown = null;
  /** The room the panel was built in (`deps.room`). */
  private room: string | null = null;
  private portFailures = 0;
  /** Counts mounts, so a slow storage read for an earlier page is dropped. */
  private generation = 0;
  private dead = false;
  /** Who the page's socket last said was up for bids (null: nobody). */
  private blockPlayer: string | null = null;
  private facts: WorkerFacts | null = null;
  /** Undefined until the worker has read them: no star before that. */
  private tags: ReadonlyMap<string, PlayerTag> | undefined;
  private byes: ByeList | null = null;
  private readonly onResize = (): void => this.layout();
  private readonly onOnline = (): void => this.online();
  private readonly onOffline = (): void => this.offline();

  constructor(private readonly deps: OverlayDeps) {}

  /** Begin watching the page's address. Sleeper is a single-page app: the address
   * changes without the page loading again, so it is looked at once a second. */
  start(): void {
    if (this.urlTimer !== null || this.dead) return;
    this.listenForFaults();
    this.urlTimer = this.deps.setInterval(() => this.sync(), URL_CHECK_MS);
    // A dropped network comes back: connect now instead of after the back-off. Here,
    // so every draft page (Sleeper and ESPN alike) has it.
    this.deps.document.defaultView?.addEventListener("online", this.onOnline);
    this.deps.document.defaultView?.addEventListener("offline", this.onOffline);
    this.sync();
  }

  /** Remove everything and stop for good. */
  stop(): void {
    this.dead = true;
    this.stopFaults?.();
    if (this.deps.reports !== undefined) setOutbox(null);
    if (this.urlTimer !== null) this.deps.clearInterval(this.urlTimer);
    this.urlTimer = null;
    this.deps.document.defaultView?.removeEventListener("online", this.onOnline);
    this.deps.document.defaultView?.removeEventListener("offline", this.onOffline);
    this.unmount();
  }

  /** Faults of the panel go to the worker, which holds the server's address and key. */
  private listenForFaults(): void {
    const reports = this.deps.reports;
    const view = this.deps.document.defaultView;
    if (reports === undefined) return;
    setOutbox({
      base: reports.base,
      page: () => `panel-${reports.site}`,
      pageError: (report) => this.tell({ kind: "pageError", report }),
      shared: (card, how) => this.tell({ kind: "shared", card, how }),
    });
    if (view !== null) this.stopFaults = watchStrays(view);
  }

  /** Over the open port, never one opened for this. A panel that breaks as it is first
   * drawn has no port yet: its report waits for it. */
  private tell(message: ToWorker): void {
    if (this.port !== null) this.say(message);
    else this.untold = message;
  }

  get mounted(): boolean {
    return this.host !== null;
  }

  /** The page has just heard a pick in `draftId` (see `sleeper-tap.ts`): ask the
   * server to look now. Ignored for any draft but the one shown. */
  pickSeen(draftId: string): void {
    if (this.dead || draftId !== this.draftId || this.port === null) return;
    this.say({ kind: "pickSeen" });
  }

  /** The page has heard that `draftId` itself changed: the feed reads it at once.
   * Ignored for any draft but the one shown. */
  draftSeen(draftId: string): void {
    if (this.dead || draftId !== this.draftId || this.port === null) return;
    this.say({ kind: "draftSeen" });
  }

  /** The browser says the network is back: the worker tries now rather than after
   * its wait. */
  online(): void {
    if (this.dead || this.port === null) return;
    this.say({ kind: "online" });
  }

  /** The browser says the network is gone: the worker drops its connection now, so the
   * panel says so within a moment instead of showing "Live" until the silence shows. */
  offline(): void {
    if (this.dead || this.port === null) return;
    this.say({ kind: "offline" });
  }

  /** The page's socket has told the block in `draftId`'s auction (see
   * `sleeper-tap.ts`). Ignored for any draft but the one shown. */
  block(draftId: string, news: BlockNews): void {
    if (this.dead || draftId !== this.draftId) return;
    // A different player up (or the block empty) is worth a read of the draft now; a
    // bid on the same player is not, so a bidding war adds no reads.
    const player = news.block?.playerId ?? null;
    if (player !== this.blockPlayer) {
      this.blockPlayer = player;
      if (this.port !== null) this.say({ kind: "blockSeen" });
    }
    this.store.dispatch({ kind: "block", news, heardAt: (this.deps.now ?? Date.now)() });
  }

  /** The person changed the panel's colours in the settings: redraw in the new set. */
  setTheme(theme: PanelThemeChoice): void {
    if (theme === this.theme) return;
    this.theme = theme;
    this.draw();
  }

  /** The panel's (closed) shadow root, for the tests: the page cannot ask for it. */
  get panel(): ShadowRoot | null {
    return this.root;
  }

  sync(): void {
    if (this.dead) return;
    const draftId =
      this.deps.draftId !== undefined ? this.deps.draftId() : draftIdFromUrl(this.deps.href());
    const notice = this.deps.notice?.() ?? null;
    if (notice !== this.notice) {
      this.notice = notice;
      this.draw();
    }
    if (draftId === this.draftId) {
      // Some pages rebuild their <body>; put the panel back if it was dropped.
      if (this.host !== null && !this.host.isConnected)
        this.deps.document.documentElement.append(this.host);
      // ...and the page's room for it, if the page dropped that too.
      if (this.deps.dock !== undefined) this.layout();
      return;
    }
    this.switchTo(draftId);
  }

  /** Another draft id: the same room's feed renewed keeps the panel, anything else
   * takes it down and builds again. */
  private switchTo(draftId: string | null): void {
    const room = this.deps.room?.() ?? null;
    if (this.draftId !== null && draftId !== null && room !== null && room === this.room) {
      this.renew(draftId);
      return;
    }
    this.unmount();
    this.room = room;
    if (draftId !== null) void this.mount(draftId);
  }

  /** The same draft under a new feed id (the server or the worker restarted): ask for
   * the new one and keep the panel, with its board, until that answers. */
  private renew(draftId: string): void {
    this.draftId = draftId;
    // Still being built: it asks for the new id when it is.
    if (this.host === null) return;
    if (this.chosen && this.slot !== null) {
      void rememberSlot(this.deps.storage, draftId, this.slot, this.managerId).catch(
        () => undefined,
      );
    }
    this.stopRenewWait();
    this.renewTimer = this.deps.setTimeout(() => {
      this.renewTimer = null;
      this.status({ phase: "waiting", attempt: 1, retryInMs: 0, why: "" });
    }, RENEW_WAIT_MS);
    if (this.port !== null) this.say({ kind: "watch", draftId, slot: this.slot });
    else if (this.reconnectTimer === null) {
      this.portFailures = 0;
      this.openPort();
    }
  }

  private stopRenewWait(): void {
    if (this.renewTimer !== null) this.deps.clearTimeout(this.renewTimer);
    this.renewTimer = null;
  }

  private async mount(draftId: string): Promise<void> {
    this.draftId = draftId;
    this.generation += 1;
    const generation = this.generation;
    let slot: number | null;
    let collapsed = false;
    let chosen = false;
    let managerId: string | null = null;
    try {
      const memory = await loadPanelMemory(this.deps.storage);
      chosen = memory.slots[draftId] !== undefined;
      managerId = memory.managers[draftId] ?? null;
      slot = memory.slots[draftId] ?? this.deps.defaultSlot?.(draftId) ?? null;
      collapsed = memory.collapsed;
      this.theme = memory.theme;
    } catch {
      // Nothing remembered: the person is asked for their team again.
      slot = this.deps.defaultSlot?.(draftId) ?? null;
    }
    if (this.dead || this.generation !== generation) return;
    this.slot = slot;
    this.managerId = managerId;
    this.seatNotice = null;
    this.chosen = chosen;
    this.unsettled = chosen;
    this.ownColumn = null;
    this.collapsed = collapsed;
    this.deps.onMount?.();
    const host = this.deps.document.createElement("div");
    host.id = HOST_ID;
    this.host = host;
    // Closed: the page's own script cannot reach into the panel to read it or to
    // press its buttons (the content script lives in a world of its own, so the
    // page cannot get at this reference either).
    this.root = host.attachShadow({ mode: "closed" });
    this.deps.document.documentElement.append(host);
    if (this.deps.dock !== undefined)
      this.deps.document.defaultView?.addEventListener("resize", this.onResize);
    this.draw();
    this.openPort();
    void this.readBlock(draftId, generation);
  }

  private async readBlock(draftId: string, generation: number): Promise<void> {
    if (this.deps.readDraft === undefined) return;
    let draft: unknown;
    try {
      draft = await this.deps.readDraft(draftId);
    } catch {
      // Sleeper didn't answer: the socket's next word fills the block in.
      return;
    }
    const news = blockFromDraft(draft, draftId);
    if (news === null || this.dead || this.generation !== generation) return;
    this.store.dispatch({ kind: "block", news });
  }

  private unmount(): void {
    this.generation += 1;
    this.draftId = null;
    this.stopRenewWait();
    this.closePort();
    if (this.reconnectTimer !== null) this.deps.clearTimeout(this.reconnectTimer);
    this.reconnectTimer = null;
    this.portFailures = 0;
    if (this.root !== null) render(null, this.root);
    this.host?.remove();
    this.host = null;
    this.hidden = false;
    this.root = null;
    this.deps.document.defaultView?.removeEventListener("resize", this.onResize);
    this.undock();
    this.store.dispatch({ kind: "reset" });
  }

  private draw(): void {
    if (this.root === null || this.host === null) return;
    this.layout();
    render(
      <>
        <style>{PANEL_CSS + ROOM_CSS}</style>
        {/* A fault in the panel stays in the panel: the draft room's page goes on. */}
        <PanelGuard
          words="The Handcuff panel stopped working"
          retry="Restart the panel"
          frame={{ theme: this.theme === "device" ? undefined : this.theme }}
          onHide={() => this.hide()}
        >
          <PictureAddressesContext.Provider value={this.deps.pictures ?? null}>
            <ByesContext.Provider value={this.byes}>
              <LookPastContext.Provider value={this.lookPast()}>
                <RoomPieces>
                  <LivePanel
                    waitCosts
                    store={this.store}
                    slot={this.slot}
                    notice={this.seatNotice ?? this.notice}
                    collapsed={this.collapsed}
                    theme={this.theme === "device" ? undefined : this.theme}
                    onChooseSlot={(slot) => this.chooseSlot(slot)}
                    onSayPresence={(slot, presence) => this.sayPresence(slot, presence)}
                    onRetry={() => this.retry()}
                    onCopyDiagnostics={() => this.copyDiagnostics()}
                    onCollapse={(collapsed) => this.setCollapsed(collapsed)}
                    onOpenSettings={() => this.say({ kind: "openSettings" })}
                    onGoByHand={(offer) => this.say({ kind: "openPractice", ...offer })}
                    tags={this.tags}
                    saveTag={this.saveTag}
                    {...(this.deps.now ? { now: this.deps.now } : {})}
                  />
                </RoomPieces>
              </LookPastContext.Provider>
            </ByesContext.Provider>
          </PictureAddressesContext.Provider>
        </PanelGuard>
      </>,
      this.root,
    );
  }

  /** A broken panel put out of the way: the page gets its room back. */
  private hide(): void {
    this.undock();
    if (this.host !== null) this.host.style.display = "none";
    this.hidden = true;
  }

  /** Place the panel: folded in the corner, docked beside the page, or floating. */
  private layout(): void {
    if (this.host === null || this.hidden) return;
    const place =
      this.deps.dock === undefined || this.collapsed
        ? null
        : dockPlace(this.deps.document.defaultView?.innerWidth ?? Number.NaN, this.deps.dock);
    if (place === null) {
      this.undock();
      this.host.style.cssText = this.collapsed ? HOST_CSS_FOLDED : HOST_CSS_OPEN;
      return;
    }
    this.host.style.cssText = dockedHostCss(place);
    const doc = this.deps.document;
    let style = doc.getElementById(DOCK_STYLE_ID);
    if (style === null) {
      style = doc.createElement("style");
      style.id = DOCK_STYLE_ID;
      (doc.head ?? doc.documentElement).append(style);
    }
    const css = pageCss(place);
    if (style.textContent !== css) style.textContent = css;
  }

  /** Give the page its whole width back. */
  private undock(): void {
    this.deps.document.getElementById(DOCK_STYLE_ID)?.remove();
  }

  private chooseSlot(slot: number): void {
    if (this.draftId === null) return;
    // Their own team is not a choice to hold on to: its column can still move.
    this.chosen = slot !== this.ownColumn;
    this.unsettled = this.ownColumn === null;
    if (slot === this.slot) return;
    void rememberSlot(this.deps.storage, this.draftId, slot).catch(() => undefined);
    this.managerId = null;
    this.seatNotice = null;
    this.follow(this.draftId, slot);
  }

  /** The live board says which column the person's own team is in. */
  private followOwnTeam(message: ChannelMessage): void {
    if (this.draftId === null || message.type !== "live") return;
    const team = this.deps.ownTeam?.() ?? null;
    if (team === null) return;
    const mine = message.snapshot.context.managers.find((m) => m.platformId === team);
    const slot = mine?.draftSlot ?? null;
    if (slot === null) return;
    this.ownColumn = slot;
    if (this.unsettled) this.chosen = slot !== this.slot;
    this.unsettled = false;
    if (!this.chosen && slot !== this.slot) {
      this.managerId = null;
      this.follow(this.draftId, slot);
    }
  }

  /** The team held is a manager, not a column: when the board moves them, so does the
   * panel (and the saved choice), with one word about it. */
  private followSeat(message: ChannelMessage): void {
    const draftId = this.draftId;
    if (draftId === null || this.slot === null || message.type !== "live") return;
    // The person's own ESPN team is followed by `followOwnTeam`; this is for a team
    // chosen (or remembered) in the panel.
    if (!this.chosen) return;
    const check = checkSeat(message.snapshot.context, this.managerId, this.slot);
    if (check.kind === "same") return;
    if (check.kind === "learn") {
      this.managerId = check.managerId;
      void rememberSlot(this.deps.storage, draftId, this.slot, check.managerId).catch(
        () => undefined,
      );
      return;
    }
    this.seatNotice = check.notice;
    this.store.dispatch({ kind: "otherTeam" });
    if (check.kind === "gone") {
      this.slot = null;
      this.managerId = null;
      this.chosen = false;
      void forgetSlot(this.deps.storage, draftId).catch(() => undefined);
    } else {
      this.slot = check.slot;
      void rememberSlot(this.deps.storage, draftId, check.slot, this.managerId).catch(
        () => undefined,
      );
    }
    this.draw();
    this.say({ kind: "watch", draftId, slot: this.slot });
  }

  private follow(draftId: string, slot: number): void {
    this.slot = slot;
    // Asked before the reset below forgets how the connection stands.
    const gone = this.port === null && this.over();
    // The predictions and advice held are another team's; the block is the draft's.
    this.store.dispatch({ kind: "otherTeam" });
    this.draw();
    // A finished draft's port is not kept open: opening one asks for this team.
    if (gone) this.openPort();
    else this.say({ kind: "watch", draftId, slot });
  }

  /** The person's word on who makes a team's picks: the worker sends it on. */
  private sayPresence(slot: number, presence: Presence): void {
    // One word at a time, so the answers cannot come back out of order.
    if (this.store.state.saying !== null) return;
    if (this.draftId === null || this.port === null) {
      this.store.dispatch({ kind: "sayFailed", detail: "Not connected; try again in a moment." });
      return;
    }
    this.store.dispatch({ kind: "saying", slot });
    this.say({ kind: "presence", slot, presence });
  }

  /** Only a Sleeper draft's sheet can be looked up (its id is all digits). The same
   * function for as long as the team is, so a redraw doesn't ask again. */
  private lookPast(): LookPast | undefined {
    const { draftId, slot } = this;
    if (draftId === null || slot === null || !SLEEPER_ID.test(draftId)) return undefined;
    const key = `${draftId}|${slot}`;
    if (this.looker?.key !== key) {
      const look: LookPast = (name) =>
        this.finds.ask((ask) => {
          if (this.port === null) return false;
          this.say({ kind: "find", ask, slot, name });
          return true;
        });
      this.looker = { key, look };
    }
    return this.looker.look;
  }

  private setCollapsed(collapsed: boolean): void {
    this.collapsed = collapsed;
    void rememberCollapsed(this.deps.storage, collapsed).catch(() => undefined);
    this.draw();
  }

  private retry(): void {
    if (this.port === null) {
      // Asked while a reconnect waits: this try replaces it. Left set, it would open a
      // second port and leave this one, and the worker's channel for it, open.
      if (this.reconnectTimer !== null) this.deps.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
      this.portFailures = 0;
      this.openPort();
    } else {
      this.say({ kind: "retry" });
    }
  }

  /** Put what a bug report needs on the clipboard (see `core/diagnostics.ts`: never
   * the key). True if it was copied. */
  async copyDiagnostics(): Promise<boolean> {
    const href = this.deps.href();
    const text = buildDiagnostics({
      status: this.store.state.connection,
      facts: this.facts,
      build: this.deps.build ?? "unknown",
      site: /espn\./.test(href) ? "espn" : /sleeper\./.test(href) ? "sleeper" : "other",
      now: new Date((this.deps.now ?? Date.now)()),
    });
    try {
      if (this.deps.copy !== undefined) return await this.deps.copy(text);
      await this.deps.document.defaultView?.navigator.clipboard.writeText(text);
      return true;
    } catch {
      return false;
    }
  }

  private say(message: ToWorker): void {
    try {
      this.port?.postMessage(message);
    } catch {
      this.portLost();
    }
  }

  private status(status: ChannelStatus): void {
    this.store.dispatch({ kind: "status", status, at: (this.deps.now ?? Date.now)() });
  }

  private openPort(): void {
    if (this.draftId === null || this.dead) return;
    let port: WorkerPort;
    try {
      port = this.deps.connect();
    } catch {
      // The extension was reloaded or removed under this page. The old content
      // script can never reach the new worker; the page has to be loaded again.
      this.status({ phase: "stopped", reason: "reload", detail: "" });
      return;
    }
    this.port = port;
    port.onMessage((raw) => {
      if (this.port !== port) return;
      const message = raw as ToPage | null;
      if (typeof message !== "object" || message === null) return;
      this.portFailures = 0;
      if (message.kind === "status") {
        this.status(message.status);
        this.keepAwake();
      } else if (message.kind === "message") {
        const heard = message.message;
        if (heard.type === "moved" && this.deps.moved !== undefined) {
          // The channel closes right after: leave it for the new feed before the close
          // is shown as "Not found".
          this.deps.moved(heard.draftId, heard.slot);
          this.sync();
          return;
        }
        this.stopRenewWait();
        this.store.dispatch({
          kind: "message",
          message: message.message,
          heardAt: (this.deps.now ?? Date.now)(),
        });
        this.followOwnTeam(message.message);
        this.followSeat(message.message);
      } else if (message.kind === "presence") this.presenceAnswered(message.result);
      else if (message.kind === "facts") this.facts = message.facts;
      else if (message.kind === "found") this.finds.answer(message.ask, message.rows);
      else if (message.kind === "tagSaved") this.saves.answer(message.ask, message.ok);
      else if (message.kind === "byes") {
        this.byes = message.list;
        this.draw();
      } else if (message.kind === "tags") {
        this.tags = tagsById(message.tags);
        this.draw();
      }
    });
    port.onDisconnect(() => {
      if (this.port === port) this.portLost();
    });
    this.startPing();
    this.say({ kind: "watch", draftId: this.draftId, slot: this.slot });
    // Asked again on each connection until a list has arrived.
    if (this.deps.pictures !== undefined && this.byes === null) {
      this.say({ kind: "byes" });
    }
    const untold = this.untold;
    this.untold = null;
    if (untold !== null) this.say(untold);
  }

  /** Whether the draft shown is over: nothing more comes from the server. */
  private over(): boolean {
    const connection = this.store.state.connection;
    return connection?.phase === "stopped" && connection.reason === "finished";
  }

  /** A ping keeps the worker from being stopped; a finished draft needs no worker. */
  private keepAwake(): void {
    if (this.over()) this.stopPing();
    else this.startPing();
  }

  private startPing(): void {
    this.pingTimer ??= this.deps.setInterval(() => this.say({ kind: "ping" }), PING_MS);
  }

  private stopPing(): void {
    if (this.pingTimer !== null) this.deps.clearInterval(this.pingTimer);
    this.pingTimer = null;
  }

  private presenceAnswered(result: PresenceResult): void {
    this.store.dispatch(
      result.ok
        ? { kind: "said", teams: result.teams }
        : { kind: "sayFailed", detail: result.detail },
    );
  }

  private closePort(): void {
    this.stopPing();
    const port = this.port;
    this.port = null;
    try {
      port?.disconnect();
    } catch {
      // Already gone.
    }
  }

  /** The worker went away (the browser stops idle workers; an update restarts
   * them). Connect again, a little later each time, and not for ever. */
  private portLost(): void {
    this.closePort();
    this.saves.lost(); // their answers went with the worker
    if (this.store.state.saying !== null) {
      // The word went with the worker; the answer will not come.
      this.store.dispatch({ kind: "sayFailed", detail: "The connection dropped; try again." });
    }
    if (this.draftId === null || this.dead || this.reconnectTimer !== null) return;
    // The worker was stopped with the draft over: the board stays as it is.
    if (this.over()) return;
    this.portFailures += 1;
    if (this.portFailures > MAX_PORT_FAILURES) {
      this.status({ phase: "stopped", reason: "gaveUp", detail: "" });
      return;
    }
    const wait = Math.min(RECONNECT_MAX_MS, RECONNECT_START_MS * 2 ** (this.portFailures - 1));
    this.status({ phase: "waiting", attempt: this.portFailures, retryInMs: wait, why: "" });
    this.reconnectTimer = this.deps.setTimeout(() => {
      this.reconnectTimer = null;
      this.openPort();
    }, wait);
  }
}
