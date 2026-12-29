import { fireEvent, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { BlockNews } from "../src/core/auction-block";
import { demoAuctionMessages, demoMessages } from "../src/demo/scenario";
import {
  HOST_ID,
  MAX_PORT_FAILURES,
  Overlay,
  RENEW_WAIT_MS,
  draftIdFromUrl,
  type OverlayDeps,
  type WorkerPort,
} from "../src/extension/overlay";
import { DOCK_GAP, DOCK_STYLE_ID, ESPN_DOCK, PANEL_WIDTH, pageCss } from "../src/extension/dock";
import { ROOM_CSS } from "../src/extension/room.styles";
import type { ToPage, ToWorker } from "../src/extension/protocol";
import { FakeStorage, FakeTimers, demo, settle } from "./helpers";

describe("draftIdFromUrl", () => {
  it("finds the draft on a Sleeper draft page", () => {
    expect(draftIdFromUrl("https://sleeper.com/draft/nfl/1234567890")).toBe("1234567890");
    expect(draftIdFromUrl("https://sleeper.com/draft/nfl/1234567890/?ftue=1#x")).toBe("1234567890");
    expect(draftIdFromUrl("https://sleeper.app/draft/nfl/42")).toBe("42");
  });

  it.each([
    "https://sleeper.com/",
    "https://sleeper.com/leagues/123/draft",
    "https://sleeper.com/draft/nba/123",
    "https://sleeper.com/draft/nfl/abc",
    "https://sleeper.com/draft/nfl/123abc",
    "https://evil.test/draft/nfl/123",
    "https://sleeper.com.evil.test/draft/nfl/123",
    "not a url",
    `https://sleeper.com/draft/nfl/${"1".repeat(26)}`,
  ])("finds none in %s", (href) => {
    expect(draftIdFromUrl(href)).toBeNull();
  });
});

class Port implements WorkerPort {
  readonly said: ToWorker[] = [];
  closed = false;
  breaks = false;
  private messageListener: ((message: unknown) => void) | null = null;
  private disconnectListener: (() => void) | null = null;
  postMessage(message: ToWorker): void {
    if (this.breaks) throw new Error("disconnected port");
    this.said.push(message);
  }
  disconnect(): void {
    this.closed = true;
  }
  onMessage(listener: (message: unknown) => void): void {
    this.messageListener = listener;
  }
  onDisconnect(listener: () => void): void {
    this.disconnectListener = listener;
  }
  // -- what the worker does
  send(message: ToPage | null): void {
    this.messageListener?.(message);
  }
  drop(): void {
    this.disconnectListener?.();
  }
}

/** Deps the next Rig's overlay is given on top of its own (ESPN pages set these). */
let extraDeps: Partial<OverlayDeps> = {};

class Rig {
  href = "https://sleeper.com/draft/nfl/123";
  readonly ports: Port[] = [];
  readonly storage = new FakeStorage();
  readonly timers = new FakeTimers();
  private readonly intervals = new Map<
    number,
    { callback: () => void; ms: number; handle: unknown }
  >();
  private nextInterval = 1;
  invalidated = false;
  readonly overlay = new Overlay({
    document,
    href: () => this.href,
    connect: () => {
      if (this.invalidated) throw new Error("Extension context invalidated.");
      const port = new Port();
      this.ports.push(port);
      return port;
    },
    storage: this.storage,
    setInterval: (callback, ms) => {
      const id = this.nextInterval++;
      const tick = (): void => {
        const entry = this.intervals.get(id);
        if (entry === undefined) return;
        entry.handle = this.timers.set(tick, ms);
        callback();
      };
      this.intervals.set(id, { callback, ms, handle: this.timers.set(tick, ms) });
      return id;
    },
    clearInterval: (id) => {
      const entry = this.intervals.get(id as number);
      if (entry !== undefined) this.timers.clear(entry.handle);
      this.intervals.delete(id as number);
    },
    setTimeout: (callback, ms) => this.timers.set(callback, ms),
    clearTimeout: (handle) => this.timers.clear(handle),
    ...extraDeps,
  });

  get port(): Port {
    const port = this.ports.at(-1);
    if (port === undefined) throw new Error("no port yet");
    return port;
  }

  get host(): HTMLElement | null {
    return document.getElementById(HOST_ID);
  }

  get text(): string {
    return this.overlay.panel?.textContent ?? "";
  }

  /** Wait until the panel shows `text` (it draws after the browser's next frame). */
  async see(text: string): Promise<void> {
    await waitFor(() =>
      expect(this.text.replace(/^[^]*\.otc-pill:focus-visible \{[^}]*\}\s*/, "")).toContain(text),
    );
  }

  /** The panel's button whose label holds `text` (or whose aria-label is `text`), once it is there. */
  async button(text: string): Promise<HTMLButtonElement> {
    return waitFor(() => {
      const all = [...(this.overlay.panel?.querySelectorAll("button") ?? [])];
      const found = all.find(
        (b) => b.getAttribute("aria-label") === text || (b.textContent ?? "").includes(text),
      );
      if (found === undefined) throw new Error(`no button "${text}" yet`);
      return found;
    });
  }

  /** Choose another team: open "My team", "Not my team?", and the team's button. */
  async changeTeam(slot: number): Promise<void> {
    (await this.button("My team:")).click();
    (await this.button("Not my team?")).click();
    const choice = await waitFor(() => {
      const buttons = [...(this.overlay.panel?.querySelectorAll(".otc-picker button") ?? [])];
      const found = buttons.find((b) => b.querySelector("span")?.textContent === String(slot));
      if (found === undefined) throw new Error(`no team ${slot} yet`);
      return found as HTMLButtonElement;
    });
    choice.click();
    await settle();
  }

  feed(options = {}): void {
    this.port.send({ kind: "status", status: { phase: "open" } });
    for (const message of demoMessages(demo(options))) this.port.send({ kind: "message", message });
  }

  async start(): Promise<void> {
    this.overlay.start();
    await settle();
  }
}

let current: Rig | null = null;
function rig(deps: Partial<OverlayDeps> = {}): Rig {
  extraDeps = { ...extraDeps, ...deps };
  current = new Rig();
  return current;
}

afterEach(() => {
  extraDeps = {};
  current?.overlay.stop();
  current = null;
  document.getElementById(HOST_ID)?.remove();
});

describe("Overlay", () => {
  it("does nothing on a page that is not a draft", async () => {
    const r = rig();
    r.href = "https://sleeper.com/leagues/1";
    await r.start();
    expect(r.host).toBeNull();
    expect(r.ports).toHaveLength(0);
  });

  it("puts the panel on a draft page, in a shadow root, and asks the worker for the draft", async () => {
    const r = rig();
    await r.start();
    expect(r.overlay.mounted).toBe(true);
    expect(r.host?.parentElement).toBe(document.documentElement);
    expect(r.overlay.panel?.querySelector("style")?.textContent).toContain(".otc");
    // Closed to the page: its script cannot reach in to read the panel or press its buttons.
    expect(r.overlay.panel?.mode).toBe("closed");
    expect(r.host?.shadowRoot).toBeNull();
    expect(r.port.said).toEqual([{ kind: "watch", draftId: "123", slot: null }]);
    r.feed();
    await settle();
    await r.see("Which team is yours?");
  });

  it("passes on the page's pick hints for the draft it shows, and only that one", async () => {
    const r = rig();
    r.overlay.pickSeen("123"); // not started: no port
    await r.start();
    const port = r.port;
    r.overlay.pickSeen("999");
    expect(port.said).toHaveLength(1);
    r.overlay.pickSeen("123");
    expect(port.said).toEqual([
      { kind: "watch", draftId: "123", slot: null },
      { kind: "pickSeen" },
    ]);
    r.overlay.stop();
    r.overlay.pickSeen("123");
    expect(port.said).toHaveLength(2);
  });

  it("tells the worker when the browser says the network is back", async () => {
    const r = rig();
    r.overlay.online(); // not started: no port
    await r.start();
    const port = r.port;
    r.overlay.online();
    expect(port.said).toEqual([{ kind: "watch", draftId: "123", slot: null }, { kind: "online" }]);
    r.overlay.stop();
    r.overlay.online();
    expect(port.said).toHaveLength(2);
  });

  it("tells the worker when the browser says the network is gone, until stopped", async () => {
    const r = rig();
    r.overlay.offline(); // not started: no port
    await r.start();
    const port = r.port;
    r.overlay.offline();
    expect(port.said.at(-1)).toEqual({ kind: "offline" });
    window.dispatchEvent(new Event("offline"));
    expect(port.said.at(-1)).toEqual({ kind: "offline" });
    expect(port.said.filter((m) => (m as { kind: string }).kind === "offline")).toHaveLength(2);
    r.overlay.stop();
    const said = port.said.length;
    window.dispatchEvent(new Event("offline"));
    r.overlay.offline();
    expect(port.said).toHaveLength(said);
  });

  it("hears the browser say the network is back by itself, on any draft page, until stopped", async () => {
    // ESPN's draft room had no one listening: its panel waited out the whole back-off.
    const r = rig();
    await r.start();
    const port = r.port;
    window.dispatchEvent(new Event("online"));
    expect(port.said.at(-1)).toEqual({ kind: "online" });
    r.overlay.stop();
    const said = port.said.length;
    window.dispatchEvent(new Event("online"));
    expect(port.said).toHaveLength(said);
  });

  it("remembers the person's team for the draft", async () => {
    const r = rig();
    await r.start();
    r.feed();
    await settle();
    (await r.button("Your Team")).click();
    await settle();
    expect(r.port.said.at(-1)).toEqual({ kind: "watch", draftId: "123", slot: 7 });
    expect(r.storage.data.slots).toEqual({ "123": 7 });
    r.feed();
    await settle();
    await r.see("You're on the clock");
    await r.see("Trey McBride");
    r.overlay.stop();
    const again = rig();
    again.storage.data = r.storage.data;
    await again.start();
    expect(again.port.said).toEqual([{ kind: "watch", draftId: "123", slot: 7 }]);
  });

  it("passes the person's word on a team to the worker and shows the answer", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    r.feed();
    await settle();
    (await r.button("Opponents")).click();
    await settle();
    const group = (): Element =>
      r.overlay.panel!.querySelector('[aria-label="Who picks for Screen Pass Society"]')!;
    const choice = (label: string): HTMLButtonElement =>
      [...group().querySelectorAll("button")].find((b) => b.textContent === label)!;
    const who = (): HTMLButtonElement =>
      [...r.overlay.panel!.querySelectorAll<HTMLButtonElement>("button[aria-expanded]")].find((b) =>
        b.textContent.startsWith("Who picks for Screen Pass Society:"),
      )!;
    await waitFor(() => expect(who()).toBeTruthy());
    who().click();
    await waitFor(() => expect(group()).toBeTruthy());
    choice("On autopick").click();
    await settle();
    expect(r.port.said.at(-1)).toEqual({ kind: "presence", slot: 9, presence: "autopick" });
    await waitFor(() => expect(choice("Here").getAttribute("aria-disabled")).toBe("true"));
    r.port.send({
      kind: "presence",
      result: { ok: true, teams: [{ slot: 9, presence: "autopick" }] },
    });
    // The answer is in: the switch closes, and the button says the word.
    await waitFor(() => expect(who().getAttribute("aria-expanded")).toBe("false"));
    expect(who().textContent).toContain("On autopick");
    who().click();
    await waitFor(() => expect(group()).toBeTruthy());
    expect(choice("Here").getAttribute("aria-disabled")).toBeNull();

    choice("Here").click();
    await settle();
    r.port.send({
      kind: "presence",
      result: { ok: false, detail: "We can't connect. Check your internet, then try again." },
    });
    await r.see("We can't connect. Check your internet, then try again.");

    // A word whose worker goes away is not left hanging.
    choice("Here").click();
    await settle();
    r.port.drop();
    await r.see("The connection dropped; try again.");
    choice("Auto").click();
    await r.see("Not connected; try again in a moment.");
  });

  it("folds away to a pill, opens again, and remembers which", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    r.feed();
    await settle();
    (await r.button("Collapse panel")).click();
    await settle();
    expect(r.storage.data.collapsed).toBe(true);
    expect(r.overlay.panel?.querySelector('[data-testid="otc-panel"]')).toBeNull();
    expect(r.host?.style.cssText).not.toContain("top");
    (r.overlay.panel?.querySelector(".otc-pill") as HTMLButtonElement).click();
    await settle();
    expect(r.storage.data.collapsed).toBe(false);
    await r.see("Trey McBride");
  });

  it("keeps its message line and its focus in the closed shadow root", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 }, collapsed: true };
    await r.start();
    r.feed({ picksMade: 20 });
    await settle();
    const live = (): HTMLElement =>
      r.overlay.panel?.querySelector('[data-testid="otc-live"]') as HTMLElement;
    const inside = (): Element | null =>
      (r.overlay.panel?.getRootNode() as ShadowRoot).activeElement;
    await waitFor(() => expect(live()).toBeTruthy());
    await waitFor(() => expect(live().textContent).not.toBe(""));
    const before = live();
    expect(before.textContent).toMatch(/^You're up (next|in \d+ picks)$/);
    // The draft room's own search box has focus: a turn starting must not take it.
    const theirs = document.createElement("input");
    document.body.append(theirs);
    theirs.focus();
    for (const message of demoMessages(demo({ picksMade: 30 }))) {
      r.port.send({ kind: "message", message });
    }
    await waitFor(() => expect(live().textContent).toMatch(/^You're on the clock\. Best pick: /));
    expect(live()).toBe(before);
    expect(document.activeElement).toBe(theirs);
    expect(inside()).toBeNull();
    theirs.remove();
    // Unfolding with the keyboard lands on the fold button, folding on the pill.
    const pill = r.overlay.panel?.querySelector(".otc-pill") as HTMLButtonElement;
    pill.focus();
    pill.click();
    await waitFor(() => expect(inside()?.getAttribute("aria-label")).toBe("Collapse panel"));
    (inside() as HTMLButtonElement).click();
    await waitFor(() => expect(inside()?.classList.contains("otc-pill")).toBe(true));
  });

  it("moves focus to the clock heading when My team closes itself in the shadow root", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    r.feed({ picksMade: 20 });
    await settle();
    (await r.button("My team:")).click();
    const inside = (): Element | null =>
      (r.overlay.panel?.getRootNode() as ShadowRoot).activeElement;
    await waitFor(() => expect(inside()?.getAttribute("aria-label")).toBe("My team"));
    for (const message of demoMessages(demo({ picksMade: 30 }))) {
      r.port.send({ kind: "message", message });
    }
    await waitFor(() => expect(inside()?.classList.contains("otc-clock-head")).toBe(true));
    expect(r.overlay.panel?.querySelector(".otc-sheet")).toBeNull();
  });

  it("follows the page to another draft and away from drafts", async () => {
    const r = rig();
    await r.start();
    const first = r.port;
    r.href = "https://sleeper.com/draft/nfl/456";
    r.timers.advance(1000);
    await settle();
    expect(first.closed).toBe(true);
    expect(r.ports).toHaveLength(2);
    expect(r.port.said).toEqual([{ kind: "watch", draftId: "456", slot: null }]);
    expect(document.querySelectorAll(`#${HOST_ID}`)).toHaveLength(1);
    r.href = "https://sleeper.com/leagues/1";
    r.timers.advance(1000);
    await settle();
    expect(r.host).toBeNull();
    expect(r.port.closed).toBe(true);
    expect(r.timers.waiting).toBe(1); // only the look at the address goes on
  });

  it("ignores what still arrives on the last draft's connection", async () => {
    const r = rig();
    await r.start();
    const first = r.port;
    r.href = "https://sleeper.com/draft/nfl/456";
    r.timers.advance(1000);
    await settle();
    first.send({ kind: "status", status: { phase: "open" } });
    for (const message of demoMessages(demo())) first.send({ kind: "message", message });
    r.port.send({ kind: "status", status: { phase: "connecting", attempt: 1 } });
    await new Promise((resolve) => setTimeout(resolve, 100));
    expect(r.overlay.panel?.querySelector(".otc-picker")).toBeNull();
  });

  it("puts the panel back if the page drops it", async () => {
    const r = rig();
    await r.start();
    r.host?.remove();
    r.timers.advance(1000);
    expect(r.host?.isConnected).toBe(true);
    expect(r.ports).toHaveLength(1);
  });

  it("keeps the worker awake while it is shown", async () => {
    const r = rig();
    await r.start();
    r.timers.advance(60_000);
    expect(r.port.said.filter((message) => message.kind === "ping")).toHaveLength(3);
  });

  it("passes the buttons on to the worker", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    r.feed();
    r.port.send({
      kind: "status",
      status: { phase: "waiting", attempt: 1, retryInMs: 2000, why: "" },
    });
    r.port.send(null);
    await settle();
    (await r.button("Settings")).click();
    (await r.button("Try now")).click();
    expect(r.port.said.slice(1)).toEqual([{ kind: "openSettings" }, { kind: "retry" }]);
  });

  it("copies diagnostics from the panel, with what the worker said and never a key", async () => {
    const copied: string[] = [];
    const r = rig({ build: "9.9.9", copy: (text) => (copied.push(text), Promise.resolve(true)) });
    await r.start();
    r.port.send({ kind: "facts", facts: { server: "https://example.test", feed: "ok" } });
    r.port.send({
      kind: "status",
      status: { phase: "waiting", attempt: 2, retryInMs: 2000, why: "", code: 1006 },
    });
    await settle();
    (await r.button("Copy diagnostics")).click();
    await r.see("Copied");
    expect(copied).toHaveLength(1);
    expect(copied[0]).toContain("build: 9.9.9");
    expect(copied[0]).toContain("server: https://example.test");
    expect(copied[0]).toContain("close code: 1006");
  });

  it.each([
    ["https://fantasy.espn.com/football/draft?leagueId=1", "page: espn"],
    ["https://sleeper.com/draft/nfl/123", "page: sleeper"],
  ])("names the page in the diagnostics (%s)", async (href, line) => {
    const copied: string[] = [];
    const r = rig({
      copy: (text) => (copied.push(text), Promise.resolve(true)),
      draftId: () => "123",
    });
    r.href = href;
    await r.start();
    r.port.send({
      kind: "status",
      status: { phase: "waiting", attempt: 1, retryInMs: 2000, why: "", code: 1006 },
    });
    await settle();
    (await r.button("Copy diagnostics")).click();
    await r.see("Copied");
    expect(copied[0]).toContain(line);
  });

  it("offers the copy button over a board that has gone stale, and by itself on the start screen", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    r.port.send({
      kind: "status",
      status: { phase: "stopped", reason: "notFound", detail: "" },
    });
    await settle();
    await r.button("Copy diagnostics");
    r.feed();
    r.port.send({
      kind: "status",
      status: { phase: "waiting", attempt: 1, retryInMs: 2000, why: "", code: 1006 },
    });
    await settle();
    await r.see("Connection lost");
    // Over a board, a blip needs no bug report: the button comes after 30 s of trouble.
    expect(r.text).not.toContain("Copy diagnostics");
  });

  it("says when the copy didn't work", async () => {
    const r = rig({ copy: () => Promise.reject(new Error("no clipboard")) });
    await r.start();
    r.port.send({
      kind: "status",
      status: { phase: "waiting", attempt: 1, retryInMs: 2000, why: "", code: 1006 },
    });
    await settle();
    (await r.button("Copy diagnostics")).click();
    await r.see("Couldn't copy");
  });

  it("reconnects to a worker that went away, a little later each time", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    r.feed();
    r.port.drop();
    await settle();
    await r.see("Trying again in 1 s");
    r.timers.advance(1000);
    expect(r.ports).toHaveLength(2);
    expect(r.port.said).toEqual([{ kind: "watch", draftId: "123", slot: 7 }]);
    r.port.drop();
    r.timers.advance(1999);
    expect(r.ports).toHaveLength(2);
    r.timers.advance(1);
    expect(r.ports).toHaveLength(3);
    r.feed(); // the worker answers: the count starts again
    r.port.drop();
    r.timers.advance(1000);
    expect(r.ports).toHaveLength(4);
  });

  it("opens one port when the person asks while a reconnect is waiting", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    r.feed();
    r.port.drop();
    await r.see("Trying again in 1 s");
    (await r.button("Try now")).click();
    expect(r.ports).toHaveLength(2);
    // The wait that was cancelled does not open a second one as well; that one would
    // leave the first open to the worker, with a live channel nothing reads.
    r.timers.advance(600_000);
    expect(r.ports).toHaveLength(2);
    expect(r.port.closed).toBe(false);
    expect(r.port.said.filter((said) => said.kind !== "ping")).toEqual([
      { kind: "watch", draftId: "123", slot: 7 },
    ]);
  });

  it("stops trying after too many failures, until the person asks", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    r.feed();
    for (let i = 0; i < MAX_PORT_FAILURES + 1; i += 1) {
      r.port.drop();
      r.timers.advance(30_000);
    }
    await settle();
    const ports = r.ports.length;
    expect(ports).toBe(MAX_PORT_FAILURES + 1);
    r.timers.advance(600_000);
    expect(r.ports).toHaveLength(ports);
    await r.see("We couldn't connect after several tries. Check your internet, then try again.");
    (await r.button("Try again")).click();
    expect(r.ports).toHaveLength(ports + 1);
  });

  it("treats a port that throws as a lost worker", async () => {
    const r = rig();
    await r.start();
    r.port.breaks = true;
    r.timers.advance(20_000); // the ping fails
    expect(r.port.closed).toBe(true);
    r.timers.advance(1000);
    expect(r.ports).toHaveLength(2);
  });

  it("asks for a reload when the extension was updated under the page", async () => {
    const r = rig();
    await r.start();
    r.invalidated = true;
    r.port.drop();
    r.timers.advance(1000);
    await settle();
    await r.see("Handcuff was updated. Reload this page to reconnect.");
    r.timers.advance(600_000);
    expect(r.ports).toHaveLength(1);
  });

  it("still shows the panel when nothing can be remembered", async () => {
    const r = rig();
    r.storage.fail = true;
    await r.start();
    r.feed();
    await settle();
    (await r.button("Your Team")).click();
    await settle();
    expect(r.port.said.at(-1)).toEqual({ kind: "watch", draftId: "123", slot: 7 });
  });

  it("stop() removes everything and start() after it does nothing", async () => {
    const r = rig();
    await r.start();
    r.overlay.start(); // twice is once
    r.overlay.stop();
    expect(r.host).toBeNull();
    expect(r.port.closed).toBe(true);
    expect(r.timers.waiting).toBe(0);
    r.overlay.start();
    r.overlay.sync();
    await settle();
    expect(r.host).toBeNull();
  });

  it("drops a slow start for a page the person has already left", async () => {
    const r = rig();
    r.overlay.start();
    r.href = "https://sleeper.com/leagues/1";
    r.overlay.sync();
    await settle();
    expect(r.host).toBeNull();
    expect(r.ports).toHaveLength(0);
  });

  it("follows the draft it is given and starts on the given team (ESPN)", async () => {
    const FEED = `espn-${"0a".repeat(16)}`;
    let feed: string | null = null;
    extraDeps = { draftId: () => feed, defaultSlot: (id) => (id === FEED ? 4 : null) };
    const r = rig();
    r.href = "https://fantasy.espn.com/football/draft?leagueId=77";
    await r.start();
    expect(r.ports).toHaveLength(0);
    feed = FEED;
    r.overlay.sync();
    await settle();
    expect(r.port.said).toEqual([{ kind: "watch", draftId: FEED, slot: 4 }]);
  });

  it("shows what it is told to say, until that changes (ESPN)", async () => {
    const FEED = `espn-${"0a".repeat(16)}`;
    let notice: string | null = "Still reading ESPN's ranking.";
    extraDeps = { draftId: () => FEED, defaultSlot: () => 4, notice: () => notice };
    const r = rig();
    await r.start();
    r.overlay.sync();
    await settle();
    expect(r.overlay.panel?.textContent).toContain(notice);
    notice = null;
    r.overlay.sync();
    await settle();
    expect(r.overlay.panel?.textContent).not.toContain("Still reading");
  });

  it("moves to the feed another tab took the draft over with, before the old channel's close shows (ESPN)", async () => {
    const OLD = `espn-${"0a".repeat(16)}`;
    const NEW = `espn-${"0b".repeat(16)}`;
    let feed = OLD;
    extraDeps = {
      draftId: () => feed,
      defaultSlot: () => 4,
      moved: (id) => {
        feed = id;
      },
    };
    const r = rig();
    await r.start();
    const old = r.port;
    expect(old.said).toEqual([{ kind: "watch", draftId: OLD, slot: 4 }]);
    old.send({ kind: "status", status: { phase: "open" } });
    old.send({ kind: "message", message: { type: "moved", draftId: NEW, slot: 4 } });
    // The old channel's close, as the server sends it right after.
    old.send({ kind: "status", status: { phase: "stopped", reason: "notFound", detail: "" } });
    await settle();
    expect(old.closed).toBe(true);
    expect(r.port.said).toEqual([{ kind: "watch", draftId: NEW, slot: 4 }]);
    expect(r.overlay.panel?.textContent ?? "").not.toContain("Not found");
  });

  it("prefers the remembered team over the given one", async () => {
    const FEED = `espn-${"0a".repeat(16)}`;
    extraDeps = { draftId: () => FEED, defaultSlot: () => 4 };
    const r = rig();
    r.storage.data.slots = { [FEED]: 9 };
    await r.start();
    expect(r.port.said).toEqual([{ kind: "watch", draftId: FEED, slot: 9 }]);
  });

  it("starts on the given team when nothing can be remembered", async () => {
    extraDeps = { draftId: () => `espn-${"0a".repeat(16)}`, defaultSlot: () => 4 };
    const r = rig();
    r.storage.fail = true;
    await r.start();
    expect(r.port.said.at(-1)).toMatchObject({ slot: 4 });
  });
});

describe("Overlay: the player on the block in a Sleeper auction", () => {
  /** Feeds the demo auction for team `slot`; gives the sheet's top player. */
  function feedAuction(r: Rig, slot = 7): { id: string; name: string } {
    r.port.send({ kind: "status", status: { phase: "open" } });
    const messages = demoAuctionMessages(demo({ slot }));
    for (const message of messages) r.port.send({ kind: "message", message });
    const top = messages[1].advice.auction!.options[0]!;
    return { id: top.playerId.replace("sleeper:", ""), name: top.name };
  }

  function up(playerId: string, bid = 2, at = 10): BlockNews {
    return { block: { playerId, bid, bidderSlot: 3, nominatorSlot: 3, endsAt: null }, at };
  }

  function card(r: Rig): string | null {
    return r.overlay.panel?.querySelector('[aria-label="On the block"]')?.textContent ?? null;
  }

  it("shows the block the page tells, for the draft it shows and no other", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    r.overlay.block("123", up("1")); // not started: nothing to show it in
    await r.start();
    const top = feedAuction(r);
    await r.see("Worth to you");
    r.overlay.block("999", up(top.id));
    await settle();
    expect(card(r)).toBeNull();
    r.overlay.block("123", up(top.id));
    await waitFor(() => expect(card(r)).toContain(top.name));
    expect(card(r)).toContain("High bid $2 by");
    r.overlay.block("123", { block: null, at: 11 });
    await waitFor(() => expect(card(r)).toBeNull());
  });

  it("tells the worker only when the player on the block changes", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    const port = r.port;
    const blockSeen = () => port.said.filter((m) => m.kind === "blockSeen").length;
    r.overlay.block("123", up("1"));
    expect(blockSeen()).toBe(1);
    for (let i = 0; i < 20; i += 1) r.overlay.block("123", up("1")); // a bidding war
    expect(blockSeen()).toBe(1);
    r.overlay.block("123", up("2"));
    expect(blockSeen()).toBe(2);
    r.overlay.block("123", { block: null, at: 11 }); // sold
    expect(blockSeen()).toBe(3);
    r.overlay.block("123", { block: null, at: 12 }); // still nobody up
    expect(blockSeen()).toBe(3);
    r.overlay.block("999", up("5")); // another draft
    expect(blockSeen()).toBe(3);
  });

  it("tells the worker when the page says the draft it shows changed", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    const port = r.port;
    r.overlay.draftSeen("999");
    r.overlay.draftSeen("123");
    expect(port.said.filter((m) => m.kind === "draftSeen")).toHaveLength(1);
  });

  it("leaves out a late answer about the last draft's block", async () => {
    const answers = new Map<string, (draft: unknown) => void>();
    extraDeps = {
      readDraft: (draftId) => new Promise((resolve) => answers.set(draftId, resolve)),
    };
    const r = rig();
    r.storage.data = { slots: { "123": 7, "456": 7 } };
    await r.start();
    r.href = "https://sleeper.com/draft/nfl/456";
    r.timers.advance(1000);
    await settle();
    const top = feedAuction(r);
    await r.see("Worth to you");
    answers.get("123")?.({
      draft_id: "123",
      type: "auction",
      status: "drafting",
      metadata: { nominated_player_id: top.id, highest_offer: "4", last_action_at: "50" },
    });
    await new Promise((resolve) => setTimeout(resolve, 100));
    expect(card(r)).toBeNull();
  });

  it("reads the block from Sleeper's API when it opens, and a later word from the page wins", async () => {
    const asked: string[] = [];
    let answer: (draft: unknown) => void = () => undefined;
    extraDeps = {
      readDraft: (draftId) => {
        asked.push(draftId);
        return new Promise((resolve) => (answer = resolve));
      },
    };
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    expect(asked).toEqual(["123"]);
    const top = feedAuction(r);
    await r.see("Worth to you");
    answer({
      draft_id: "123",
      type: "auction",
      status: "drafting",
      metadata: {
        nominated_player_id: top.id,
        highest_offer: "4",
        offering_slot: "3",
        last_action_at: "50",
      },
    });
    await waitFor(() => expect(card(r)).toContain("High bid $4 by"));
    // An answer for an older moment, after the page's newer word, is left out.
    r.overlay.block("123", { block: null, at: 60 });
    await waitFor(() => expect(card(r)).toBeNull());
  });

  it("does without the API when it fails, and keeps the block across a change of team", async () => {
    extraDeps = { readDraft: () => Promise.reject(new Error("offline")) };
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    const top = feedAuction(r);
    r.overlay.block("123", up(top.id));
    await waitFor(() => expect(card(r)).toContain(top.name));
    await r.changeTeam(3);
    expect(r.port.said.at(-1)).toEqual({ kind: "watch", draftId: "123", slot: 3 });
    // The advice was team 7's and is gone; the block is the draft's and stays.
    feedAuction(r, 3);
    await waitFor(() => expect(card(r)).toContain(top.name));
  });

  it("counts down on Sleeper's clock when this computer's runs fast", async () => {
    // This clock is 30 s ahead of Sleeper's; the page's word arrives 0.2 s after
    // Sleeper's time for the bid, and bidding ends 25 s after it.
    let clock = 1_000_030_200;
    extraDeps = { now: () => clock };
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    const top = feedAuction(r);
    await r.see("Worth to you");
    const block = {
      playerId: top.id,
      bid: 2,
      bidderSlot: 3,
      nominatorSlot: 3,
      endsAt: 1_000_025_000,
    };
    r.overlay.block("123", { block, at: 1_000_000_000 });
    await waitFor(() => expect(card(r)).toContain("0:25 left"));
    // Bidding is still open by Sleeper's clock 20 s later, though this one is past it.
    clock += 20_000;
    await waitFor(() => expect(card(r)).toContain("0:05 left"), { timeout: 3_000 });
  });

  it("shows no block over a snake draft's advice", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    r.feed();
    await r.see("You're on the clock");
    r.overlay.block("123", up("1"));
    await settle();
    expect(card(r)).toBeNull();
  });
});

describe("Overlay docked beside the page (ESPN)", () => {
  const FEED = `espn-${"0a".repeat(16)}`;
  const realWidth = window.innerWidth;
  const setWidth = (width: number): void => {
    Object.defineProperty(window, "innerWidth", { configurable: true, value: width });
  };
  const pageStyle = (): string | null =>
    document.getElementById(DOCK_STYLE_ID)?.textContent ?? null;

  afterEach(() => {
    setWidth(realWidth);
    document.getElementById(DOCK_STYLE_ID)?.remove();
  });

  async function espn(width: number): Promise<Rig> {
    setWidth(width);
    extraDeps = { draftId: () => FEED, defaultSlot: () => 4, dock: ESPN_DOCK };
    const r = rig();
    await r.start();
    return r;
  }

  it("makes room on the page for the open panel", async () => {
    const r = await espn(1920);
    expect(pageStyle()).toBe(pageCss({ width: PANEL_WIDTH, gap: DOCK_GAP }));
    expect(r.host?.style.width).toBe(`${PANEL_WIDTH}px`);
    expect(document.querySelectorAll(`#${DOCK_STYLE_ID}`)).toHaveLength(1);
  });

  it("narrows the panel in a laptop window so the page keeps its width", async () => {
    const r = await espn(1366);
    const width = 1366 - ESPN_DOCK.minPageWidth - 2 * DOCK_GAP;
    expect(r.host?.style.width).toBe(`${width}px`);
    expect(pageStyle()).toBe(pageCss({ width, gap: DOCK_GAP }));
  });

  it("asks for its heading font as it is drawn, and not before", async () => {
    setWidth(1920);
    const onMount = vi.fn();
    extraDeps = { draftId: () => null, onMount };
    const none = rig();
    await none.start();
    expect(onMount).not.toHaveBeenCalled();
    extraDeps = { draftId: () => FEED, defaultSlot: () => 4, onMount };
    const r = rig();
    await r.start();
    expect(onMount).toHaveBeenCalledTimes(1);
    expect(r.overlay.panel?.querySelector("style")?.textContent).toContain(ROOM_CSS);
  });

  it("follows the window as it is resized, and floats when it gets too narrow", async () => {
    const r = await espn(1920);
    setWidth(1366);
    window.dispatchEvent(new Event("resize"));
    expect(r.host?.style.width).toBe(`${1366 - ESPN_DOCK.minPageWidth - 2 * DOCK_GAP}px`);
    setWidth(900);
    window.dispatchEvent(new Event("resize"));
    expect(pageStyle()).toBeNull();
    expect(r.host?.style.cssText).toContain("max-width");
    setWidth(1920);
    window.dispatchEvent(new Event("resize"));
    expect(pageStyle()).toBe(pageCss({ width: PANEL_WIDTH, gap: DOCK_GAP }));
  });

  it("gives the page its width back when folded, and takes it again when opened", async () => {
    const r = await espn(1920);
    r.feed();
    await settle();
    (await r.button("Collapse panel")).click();
    await settle();
    expect(pageStyle()).toBeNull();
    expect(r.host?.style.cssText).not.toContain("top");
    window.dispatchEvent(new Event("resize"));
    expect(pageStyle()).toBeNull();
    (r.overlay.panel?.querySelector(".otc-pill") as HTMLButtonElement).click();
    await settle();
    expect(pageStyle()).toBe(pageCss({ width: PANEL_WIDTH, gap: DOCK_GAP }));
  });

  it("draws in the colours the person chose for the panel, from the first draw", async () => {
    extraDeps = { draftId: () => FEED, defaultSlot: () => 4 };
    const r = rig();
    r.storage.data = { theme: "light" };
    await r.start();
    expect(r.overlay.panel?.querySelector(".otc")?.getAttribute("data-theme")).toBe("light");
    r.overlay.setTheme("dark");
    await settle();
    expect(r.overlay.panel?.querySelector(".otc")?.getAttribute("data-theme")).toBe("dark");
    r.overlay.setTheme("device");
    await settle();
    expect(r.overlay.panel?.querySelector(".otc")?.hasAttribute("data-theme")).toBe(false);
  });

  it("follows the device when no colours were chosen", async () => {
    extraDeps = { draftId: () => FEED, defaultSlot: () => 4 };
    const r = rig();
    await r.start();
    expect(r.overlay.panel?.querySelector(".otc")?.hasAttribute("data-theme")).toBe(false);
  });

  it("starts folded without taking room when it was left folded", async () => {
    setWidth(1920);
    extraDeps = { draftId: () => FEED, defaultSlot: () => 4, dock: ESPN_DOCK };
    const r = rig();
    r.storage.data = { collapsed: true };
    await r.start();
    expect(r.host).not.toBeNull();
    expect(pageStyle()).toBeNull();
  });

  it("puts the room back if the page drops it, and removes it when the panel goes", async () => {
    const r = await espn(1920);
    document.getElementById(DOCK_STYLE_ID)?.remove();
    r.overlay.sync();
    expect(pageStyle()).toBe(pageCss({ width: PANEL_WIDTH, gap: DOCK_GAP }));
    r.overlay.stop();
    expect(pageStyle()).toBeNull();
    window.dispatchEvent(new Event("resize"));
    expect(pageStyle()).toBeNull();
  });

  it("leaves the page alone when the draft ends", async () => {
    let feed: string | null = FEED;
    setWidth(1920);
    extraDeps = { draftId: () => feed, defaultSlot: () => 4, dock: ESPN_DOCK };
    const r = rig();
    await r.start();
    expect(pageStyle()).not.toBeNull();
    feed = null;
    r.overlay.sync();
    expect(r.host).toBeNull();
    expect(pageStyle()).toBeNull();
  });

  it("never touches a page that does not dock (Sleeper)", async () => {
    setWidth(1920);
    const r = rig();
    await r.start();
    expect(r.host).not.toBeNull();
    window.dispatchEvent(new Event("resize"));
    expect(pageStyle()).toBeNull();
    expect(r.host?.style.cssText).toContain("max-width");
  });
});

describe("Overlay: the person's own team (ESPN)", () => {
  const FEED = `espn-${"0a".repeat(16)}`;

  /** A live message whose board puts team "31" in `column` (null: no order yet). */
  function board(column: number | null): ToPage {
    const live = demoMessages(demo()).find((m) => m.type === "live")!;
    const managers = live.snapshot.context.managers.map((m, index) =>
      index === 0 ? { ...m, platformId: "31", draftSlot: column } : { ...m, draftSlot: null },
    );
    const context = { ...live.snapshot.context, managers };
    return { kind: "message", message: { ...live, snapshot: { ...live.snapshot, context } } };
  }

  const watched = (r: Rig): (number | null)[] =>
    r.port.said.flatMap((m) => (m.kind === "watch" ? [m.slot] : []));

  function espn(slot: number | null): Partial<OverlayDeps> {
    return { draftId: () => FEED, defaultSlot: () => slot, ownTeam: () => "31" };
  }

  it("finds the team once the draft order is known", async () => {
    const r = rig(espn(null));
    await r.start();
    r.port.send(board(null));
    expect(watched(r)).toEqual([null]);
    r.port.send(board(8));
    r.port.send(board(8));
    expect(watched(r)).toEqual([null, 8]);
    expect(r.storage.data.slots ?? {}).toEqual({}); // followed, not chosen
  });

  it("follows the team to another column", async () => {
    const r = rig(espn(4));
    await r.start();
    r.port.send(board(8));
    expect(watched(r)).toEqual([4, 8]);
  });

  it("leaves a team the person chose earlier", async () => {
    const r = rig(espn(null));
    r.storage.data.slots = { [FEED]: 9 };
    await r.start();
    r.port.send(board(8));
    expect(watched(r)).toEqual([9]);
  });

  it("leaves a team the person has just chosen", async () => {
    const r = rig(espn(null));
    await r.start();
    r.port.send({ kind: "status", status: { phase: "open" } });
    r.port.send(board(null));
    const picker = await waitFor(() => {
      const buttons = r.overlay.panel!.querySelectorAll<HTMLButtonElement>(".otc-picker button");
      expect(buttons.length).toBeGreaterThan(2);
      return buttons;
    });
    fireEvent.click(picker[2]!);
    r.port.send(board(8));
    await settle();
    expect(watched(r)).toEqual([null, 3]);
    expect(r.storage.data.slots).toEqual({ [FEED]: 3 });
  });

  const pick = async (r: Rig, column: number): Promise<void> => {
    const picker = await waitFor(() => {
      const buttons = r.overlay.panel!.querySelectorAll<HTMLButtonElement>(".otc-picker button");
      expect(buttons.length).toBeGreaterThan(2);
      return buttons;
    });
    fireEvent.click(picker[column - 1]!);
    await settle();
  };

  it("keeps following when the team the person picks is their own", async () => {
    const r = rig(espn(null));
    await r.start();
    r.port.send({ kind: "status", status: { phase: "open" } });
    r.port.send(board(null));
    await pick(r, 3);
    r.port.send(board(3)); // the first board to place it: it was their own
    r.port.send(board(8));
    expect(watched(r)).toEqual([null, 3, 8]);
  });

  it("holds a team picked over their own, and follows again once they pick their own", async () => {
    const r = rig(espn(4));
    await r.start();
    r.port.send(board(8)); // theirs is column 8
    const change = async (slot: number): Promise<void> => {
      r.feed({ slot: 8 });
      await r.changeTeam(slot);
    };
    await change(3);
    r.port.send(board(8));
    expect(watched(r)).toEqual([4, 8, 3]);
    await change(8);
    r.port.send(board(5)); // the order moved: still following their own team
    expect(watched(r)).toEqual([4, 8, 3, 8, 5]);
  });

  it("follows a remembered team that turns out to be the person's own", async () => {
    const r = rig(espn(null));
    r.storage.data.slots = { [FEED]: 4 };
    await r.start();
    r.port.send(board(4));
    r.port.send(board(8));
    expect(watched(r)).toEqual([4, 8]);
  });

  it("keeps a known column when a board has no order", async () => {
    const r = rig(espn(4));
    await r.start();
    r.port.send(board(null));
    expect(watched(r)).toEqual([4]);
  });

  it("drops the old team's advice when it moves to another column", async () => {
    const r = rig(espn(4));
    await r.start();
    r.feed({ slot: 4 });
    const best = (): Element | null => r.overlay.panel!.querySelector(".otc-best-name, .otc-plan");
    await waitFor(() => expect(best()).not.toBeNull());
    r.port.send(board(8));
    await waitFor(() => expect(best()).toBeNull());
    // Back to the first column: what was held for it is gone, not shown again.
    r.port.send(board(4));
    await new Promise((resolve) => setTimeout(resolve, 100));
    expect(best()).toBeNull();
  });
});

describe("Overlay on a finished draft", () => {
  const finished = {
    kind: "status",
    status: { phase: "stopped", reason: "finished", detail: "" },
  } as const;
  const pings = (port: Port) => port.said.filter((m) => m.kind === "ping").length;

  async function done() {
    const r = rig({ defaultSlot: () => 1 });
    await r.start();
    r.feed();
    await r.see("Live");
    r.port.send(finished);
    await r.see("Draft over");
    return r;
  }

  it("stops pinging, and leaves a stopped worker alone", async () => {
    const r = await done();
    const port = r.port;
    const before = pings(port);
    r.timers.advance(10 * 60_000);
    expect(pings(port)).toBe(before);
    port.drop();
    r.timers.advance(10 * 60_000);
    await r.see("Draft over");
    expect(r.ports).toHaveLength(1);
  });

  it("opens another draft in the same tab as usual", async () => {
    const r = await done();
    r.port.drop();
    r.href = "https://sleeper.com/draft/nfl/999";
    r.overlay.sync();
    await settle();
    expect(r.ports).toHaveLength(2);
    expect(r.port.said[0]).toMatchObject({ kind: "watch", draftId: "999" });
  });

  it("asks a new worker for another team's finished board", async () => {
    const r = await done();
    r.port.drop();
    await r.changeTeam(2);
    expect(r.ports).toHaveLength(2);
    expect(r.port.said).toContainEqual({ kind: "watch", draftId: "123", slot: 2 });
  });
});

describe("Overlay follows the team when the draft order changes", () => {
  /** A live message whose board puts manager `who` in column `column` and another
   * manager in the column `who` left (or none: `who` gone). */
  function reshuffled(order: Record<string, string>): ToPage {
    const live = demoMessages(demo()).find((m) => m.type === "live")!;
    const context = { ...live.snapshot.context, slotToManagerId: order };
    return { kind: "message", message: { ...live, snapshot: { ...live.snapshot, context } } };
  }
  const watched = (r: Rig): (number | null)[] =>
    r.port.said.flatMap((m) => (m.kind === "watch" ? [m.slot] : []));

  it("remembers who holds the chosen column, then goes where they go", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 3 } };
    await r.start();
    r.port.send({ kind: "status", status: { phase: "open" } });
    r.port.send(reshuffled({ "3": "mine", "10": "other" }));
    await settle();
    expect(r.storage.data.managers).toEqual({ "123": "mine" });
    r.port.send(reshuffled({ "10": "mine", "3": "other" }));
    await settle();
    expect(watched(r)).toEqual([3, 10]);
    expect(r.storage.data.slots).toEqual({ "123": 10 });
    await r.see("The draft order changed: your first pick is now 1.10.");
    // The same board again changes nothing.
    r.port.send(reshuffled({ "10": "mine", "3": "other" }));
    expect(watched(r)).toEqual([3, 10]);
  });

  it("uses the manager saved earlier, even if the order changed while the page was closed", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 3 }, managers: { "123": "mine" } };
    await r.start();
    r.port.send(reshuffled({ "10": "mine", "3": "other" }));
    await settle();
    expect(watched(r)).toEqual([3, 10]);
  });

  it("asks for the team again when the manager has left the draft", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 3 }, managers: { "123": "mine" } };
    await r.start();
    r.port.send(reshuffled({ "3": "other" }));
    await settle();
    expect(watched(r)).toEqual([3, null]);
    expect(r.storage.data.slots).toEqual({});
    expect(r.storage.data.managers).toEqual({});
    await r.see("no longer in this draft");
  });

  it("forgets the old manager when the person picks another team by hand", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    r.feed();
    await settle();
    expect(Object.keys(r.storage.data.managers as object)).toEqual(["123"]);
    await r.changeTeam(5);
    expect(r.storage.data.slots).toEqual({ "123": 5 });
    expect(r.storage.data.managers ?? {}).toEqual({});
  });
});

describe("Overlay when a room's feed is renewed", () => {
  let feed = "espn-a";
  let room = "77/2027/4";

  async function open() {
    feed = "espn-a";
    room = "77/2027/4";
    const r = rig({ draftId: () => feed, room: () => room, defaultSlot: () => 1 });
    await r.start();
    r.feed();
    await r.see("Live");
    return r;
  }
  const watches = (port: Port) => port.said.filter((m) => m.kind === "watch");

  it("keeps the panel, what is open and the chosen team", async () => {
    const r = await open();
    await r.changeTeam(5);
    r.feed();
    (await r.button("Opponents")).click();
    await settle();
    const host = r.host;
    const shown = r.text;
    feed = "espn-b";
    r.overlay.sync();
    await settle();
    expect(r.host).toBe(host);
    expect(r.ports).toHaveLength(1);
    expect(watches(r.port).at(-1)).toEqual({ kind: "watch", draftId: "espn-b", slot: 5 });
    expect((r.storage.data.slots as Record<string, number>)["espn-b"]).toBe(5);
    expect(r.text.length).toBeGreaterThan(shown.length / 2);
  });

  it("asks once, for the last of two new ids", async () => {
    const r = await open();
    const before = watches(r.port).length;
    feed = "espn-b";
    feed = "espn-c";
    r.overlay.sync();
    r.overlay.sync();
    expect(watches(r.port).slice(before)).toEqual([{ kind: "watch", draftId: "espn-c", slot: 1 }]);
  });

  it("builds again for another room", async () => {
    const r = await open();
    const host = r.host;
    feed = "espn-b";
    room = "78/2027/4";
    r.overlay.sync();
    await settle();
    expect(r.host).not.toBe(host);
  });

  it("says it is reconnecting when the new feed stays silent", async () => {
    const r = await open();
    feed = "espn-b";
    r.overlay.sync();
    r.timers.advance(RENEW_WAIT_MS);
    await r.see("Reconnecting");
  });
});

describe("the star beside a player, in the panel in a draft room", () => {
  const saves = (r: { port: Port }) => r.port.said.filter((m) => m.kind === "saveTag");
  async function whoLasts() {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    r.feed({ picksMade: 26 });
    (await r.button("Who lasts")).click();
    r.port.send({ kind: "tags", tags: [] });
    const star = await r.button("Jaxon Smith-Njigba on my list");
    return { r, star };
  }

  it("offers no star until the worker has sent the tags", async () => {
    const r = rig();
    r.storage.data = { slots: { "123": 7 } };
    await r.start();
    r.feed({ picksMade: 26 });
    (await r.button("Who lasts")).click();
    await settle();
    expect(r.overlay.panel?.querySelector(".otc-star")).toBeNull();
    r.port.send({ kind: "tags", tags: [] });
    await r.button("Jaxon Smith-Njigba on my list");
  });

  it("asks the worker to save a Target, and stays on once it is saved", async () => {
    const { r, star } = await whoLasts();
    expect(star.getAttribute("aria-pressed")).toBe("false");
    star.click();
    await waitFor(() => expect(star.getAttribute("aria-pressed")).toBe("true"));
    expect(saves(r)).toEqual([
      { kind: "saveTag", ask: 1, tag: { playerId: "sleeper:9027", tag: "target", note: "" } },
    ]);
    r.port.send({ kind: "tagSaved", ask: 1, ok: true });
    await settle();
    expect(star.getAttribute("aria-pressed")).toBe("true");
    expect(star.getAttribute("data-failed")).not.toBe("true");
    await r.button("My list, 1");
  });

  it("goes back off, and says so, when the worker could not save it", async () => {
    const { r, star } = await whoLasts();
    star.click();
    await waitFor(() => expect(saves(r)).toHaveLength(1));
    r.port.send({ kind: "tagSaved", ask: 1, ok: false });
    await waitFor(() => expect(star.getAttribute("aria-pressed")).toBe("false"));
    expect(star.getAttribute("data-failed")).toBe("true");
  });

  it("keeps the note of a player the prep board already had, and takes his star off", async () => {
    const { r } = await whoLasts();
    r.port.send({
      kind: "tags",
      tags: [{ playerId: "sleeper:9029", tag: "watch", note: "check his knee" }],
    });
    const star = await r.button("Jalen Hurts on my list");
    await waitFor(() => expect(star.getAttribute("aria-pressed")).toBe("true"));
    star.click();
    await waitFor(() => expect(saves(r)).toHaveLength(1));
    expect(saves(r)[0]).toEqual({
      kind: "saveTag",
      ask: 1,
      tag: { playerId: "sleeper:9029", tag: null, note: "check his knee" },
    });
  });

  it("fails a save still on its way when the worker goes away", async () => {
    const { r, star } = await whoLasts();
    star.click();
    await waitFor(() => expect(saves(r)).toHaveLength(1));
    r.port.drop();
    await waitFor(() => expect(star.getAttribute("data-failed")).toBe("true"));
    expect(star.getAttribute("aria-pressed")).toBe("false");
  });

  it("is a failed save when the worker has gone", async () => {
    const { r, star } = await whoLasts();
    r.port.breaks = true;
    star.click();
    await waitFor(() => expect(star.getAttribute("data-failed")).toBe("true"));
    expect(star.getAttribute("aria-pressed")).toBe("false");
  });
});

describe("bye weeks and pictures in ESPN's room (#2810)", () => {
  const FEED = `espn-${"0a".repeat(16)}`;
  const pictures = { head: () => "", logo: () => "" };

  it("asks for the byes again on each connection, until they arrive", async () => {
    const r = rig({ draftId: () => FEED, pictures });
    await r.start();
    r.overlay.sync();
    await settle();
    r.port.drop();
    r.timers.advance(60_000);
    await settle();
    const said = r.ports.flatMap((port) => port.said.map((message) => message.kind));
    expect(said.filter((kind) => kind === "watch").length).toBeGreaterThan(1);
    expect(said.filter((kind) => kind === "byes").length).toBeGreaterThan(1);
    r.port.send({ kind: "byes", list: { season: "2027", byes: {} } });
    r.port.drop();
    r.timers.advance(120_000);
    await settle();
    expect(r.port.said.map((message) => message.kind)).not.toContain("byes");
  });

  it("asks for none on a Sleeper draft page", async () => {
    const r = rig();
    await r.start();
    expect(r.port.said.map((message) => message.kind)).not.toContain("byes");
  });
});
