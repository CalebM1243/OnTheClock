// The phone page's list of the account's ESPN drafts, and following one to its new
// feed after the draft room is reloaded.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ChannelOptions } from "../src/core/channel";
import { parseMessage } from "../src/core/messages";
import { App, loadRemembered, type ClientLike, type TextStore } from "../src/dashboard/app";
import {
  LOOK_EVERY_MS,
  LOOK_FOR_MS,
  readDrafts,
  REQUEST_MS,
  type ReadFeeds,
} from "../src/dashboard/espn-drafts";

const KEY = "ontheclock.dashboard.v1";
const TOKEN = "dashboard-token-0123456789";
const FIRST = `espn-${"a".repeat(32)}`;
const SECOND = `espn-${"b".repeat(32)}`;
const FEED = { feedId: FIRST, leagueName: "Work League", teams: 10, slot: 3, picks: 1 };

class Store implements TextStore {
  readonly data = new Map([[KEY, JSON.stringify({ token: TOKEN, draftId: null, slots: {} })]]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function answering(body: () => unknown, status = 200) {
  return vi.fn<ReadFeeds>(() =>
    Promise.resolve({ ok: status === 200, status, json: () => Promise.resolve(body()) }),
  );
}

function show(read: ReadFeeds, store = new Store(), leagueId: string | null = null) {
  const clients: ChannelOptions[] = [];
  const createClient = (options: ChannelOptions): ClientLike => {
    clients.push(options);
    const nothing = (): void => undefined;
    return { start: nothing, retry: nothing, stop: nothing, online: nothing, offline: nothing };
  };
  render(
    <App
      serverUrl="https://draft.example"
      storage={store}
      createClient={createClient}
      readFeeds={read}
      leagueId={leagueId}
    />,
  );
  return { clients, store };
}

const pass = (ms: number): Promise<void> =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });

function visibility(state: DocumentVisibilityState): void {
  Object.defineProperty(document, "visibilityState", { value: state, configurable: true });
  document.dispatchEvent(new Event("visibilitychange"));
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  visibility("visible");
});

describe("the phone's list of ESPN drafts", () => {
  it("follows a listed draft as the person's own team", async () => {
    const read = answering(() => ({ feeds: [FEED] }));
    const { clients, store } = show(read);
    await pass(1000);
    expect(screen.getByText("Your ESPN draft is live. Follow it")).toBeTruthy();
    const [url, init] = read.mock.calls[0]!;
    expect(url).toBe("https://draft.example/api/v1/espn/feeds/mine");
    expect(init.headers.Authorization).toBe(`Bearer ${TOKEN}`);
    fireEvent.click(screen.getByRole("button", { name: /Work League/ }));
    await pass(0);
    expect(clients).toHaveLength(1);
    expect(clients[0]!.draftId).toBe(FIRST);
    expect(clients[0]!.hello).toMatchObject({ slot: 3, advice: true, token: TOKEN });
    expect(loadRemembered(store).draftId).toBe(FIRST);
    // No longer on the page: it stops asking.
    const asked = read.mock.calls.length;
    await pass(LOOK_EVERY_MS * 3);
    expect(read.mock.calls.length).toBe(asked);
  });

  it.each([
    [8, { slot: 8 }],
    [null, {}],
  ] as [number | null, { slot?: number }][])(
    "moves to the new feed, to column %s as the server says",
    async (slot, asked) => {
      const { clients, store } = show(answering(() => ({ feeds: [FEED] })));
      await pass(1000);
      fireEvent.click(screen.getByRole("button", { name: /Work League/ }));
      await pass(0);
      const moved = parseMessage(JSON.stringify({ type: "moved", draftId: SECOND, slot }));
      if (!moved.ok || moved.message.type === "beat") throw new Error("moved was not read");
      const message = moved.message;
      const entries = window.history.length;
      await act(() => clients[0]!.onMessage(message));
      await pass(0);
      // The same history entry, renamed: one Back still leaves the draft.
      expect(window.history.length).toBe(entries);
      expect(new URL(window.location.href).searchParams.get("draft")).toBe(SECOND);
      expect(window.history.state).toEqual({ ontheclockFollow: true });
      expect(clients.map((c) => c.draftId)).toEqual([FIRST, SECOND]);
      expect(clients[1]!.hello.slot).toBe(asked.slot);
      expect(loadRemembered(store).draftId).toBe(SECOND);
      expect(loadRemembered(store).slots[SECOND]).toBe(asked.slot);
    },
  );

  it("says what to do when there is none, and looks again while the page is seen", async () => {
    let feeds: unknown[] = [];
    const read = answering(() => ({ feeds }));
    show(read);
    await pass(1000);
    expect(screen.getByText(/In an ESPN league\? Your draft shows up here/)).toBeTruthy();
    visibility("hidden");
    await pass(LOOK_EVERY_MS * 4);
    expect(read).toHaveBeenCalledTimes(1);
    feeds = [FEED];
    visibility("visible");
    await pass(0);
    expect(read).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("button", { name: /Work League/ })).toBeTruthy();
    await pass(LOOK_EVERY_MS);
    expect(read).toHaveBeenCalledTimes(3);
  });

  it("keeps the line's place, unseen, while the first answer is out (#1920)", async () => {
    show(answering(() => ({ feeds: [] })));
    const held = document.querySelector<HTMLElement>(".otd-espn")!;
    expect(held.style.visibility).toBe("hidden");
    expect(held.getAttribute("aria-hidden")).toBe("true");
    await pass(1000);
    const shown = document.querySelector<HTMLElement>(".otd-espn")!;
    expect(shown.style.visibility).toBe("");
    expect(shown.textContent).toContain("In an ESPN league?");
  });

  it("gives the place up when the first answer never comes", async () => {
    show(answering(() => ({}), 500));
    await pass(1000);
    expect(document.querySelector(".otd-espn")).toBeNull();
  });

  it("says nothing of ESPN to a person whose chosen league is on Sleeper (#1832)", async () => {
    show(
      answering(() => ({ feeds: [] })),
      new Store(),
      "1190000000000000101",
    );
    await pass(1000);
    expect(screen.getByLabelText("Draft link or number")).toBeTruthy();
    expect(screen.queryByText(/Open your ESPN draft on your computer/)).toBeNull();
    expect(screen.queryByText(/Get the extension/)).toBeNull();
    expect(document.querySelector(".otd-espn")).toBeNull();
  });

  it("still offers that person an ESPN draft that is live", async () => {
    show(
      answering(() => ({ feeds: [FEED] })),
      new Store(),
      "1190000000000000101",
    );
    await pass(1000);
    expect(screen.getByText("Your ESPN draft is live. Follow it")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Work League/ })).toBeTruthy();
  });

  it("keeps the ESPN sentence for a person whose league is on ESPN", async () => {
    const store = new Store();
    store.setItem("ontheclock.league.platform.v1", "espn");
    show(
      answering(() => ({ feeds: [] })),
      store,
    );
    await pass(1000);
    const said = document.querySelector(".otd-espn")?.textContent;
    expect(said).toMatch(/^Your ESPN draft shows up here once our Chrome extension/);
    // Someone already on ESPN is not asked whether they are.
    expect(said).not.toContain("In an ESPN league?");
  });

  it("stops after half an hour until asked", async () => {
    const read = answering(() => ({ feeds: [] }));
    show(read);
    await pass(LOOK_FOR_MS + 2 * LOOK_EVERY_MS);
    const asked = read.mock.calls.length;
    expect(asked).toBeLessThanOrEqual(LOOK_FOR_MS / LOOK_EVERY_MS + 1);
    await pass(10 * LOOK_EVERY_MS);
    expect(read.mock.calls.length).toBe(asked);
    fireEvent.click(screen.getByRole("button", { name: "Look again" }));
    await pass(1000);
    expect(read.mock.calls.length).toBe(asked + 1);
  });

  it("shows nothing and stops asking when the key is refused", async () => {
    const read = answering(() => ({}), 401);
    show(read);
    await pass(10 * LOOK_EVERY_MS);
    expect(read).toHaveBeenCalledTimes(1);
    expect(screen.queryByText(/ESPN draft/)).toBeNull();
  });

  it("gives up on a request that hangs, and tries again", async () => {
    const read = vi.fn<ReadFeeds>(
      (_url, { signal }) =>
        new Promise((_resolve, reject) => {
          signal.addEventListener("abort", () => reject(new Error("aborted")));
        }),
    );
    show(read);
    await pass(1000 + REQUEST_MS + LOOK_EVERY_MS);
    expect(read).toHaveBeenCalledTimes(2);
  });

  it("asks for nothing without a key or a sign-in", async () => {
    const read = answering(() => ({ feeds: [FEED] }));
    const store = new Store();
    store.data.clear();
    show(read, store);
    await pass(LOOK_EVERY_MS * 2);
    expect(read).not.toHaveBeenCalled();
  });

  it("reads only well-formed answers", () => {
    expect(readDrafts({ feeds: [{ ...FEED, leagueName: null, slot: 99 }] })).toEqual([
      { ...FEED, leagueName: null, slot: null },
    ]);
    for (const bad of [null, {}, { feeds: [{ ...FEED, feedId: "x" }] }, { feeds: [null] }]) {
      expect(readDrafts(bad)).toBeNull();
    }
    expect(parseMessage(JSON.stringify({ type: "moved", draftId: "123", slot: null })).ok).toBe(
      false,
    );
  });
});
