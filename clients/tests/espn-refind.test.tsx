// The phone page after a server restart during an ESPN draft: the extension starts a
// new feed with a new id, the old one is "not found", and the page must find the new
// one by itself, or say so plainly and stop asking.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { ChannelOptions } from "../src/core/channel";
import { demoMessages } from "../src/demo/scenario";
import { App, loadRemembered, type ClientLike, type TextStore } from "../src/dashboard/app";
import type { ReadFeeds } from "../src/dashboard/espn-drafts";
import { matchingDraft, REFIND_EVERY_MS, REFIND_FOR_MS } from "../src/dashboard/espn-refind";
import { REQUEST_MS } from "../src/dashboard/espn-drafts";
import { demo } from "./helpers";
import { loadLive } from "../src/dashboard/live-later";

// Time stands still in these tests: the panel is here from the start.
beforeAll(loadLive);

const KEY = "ontheclock.dashboard.v1";
const TOKEN = "dashboard-token-0123456789";
const FIRST = `espn-${"a".repeat(32)}`;
const SECOND = `espn-${"b".repeat(32)}`;
const THIRD = `espn-${"c".repeat(32)}`;
const feed = (feedId: string, leagueName: string | null = "Work League", teams = 10) => ({
  feedId,
  leagueName,
  teams,
  slot: 3,
  picks: 1,
});

class Store implements TextStore {
  readonly data = new Map([[KEY, JSON.stringify({ token: TOKEN, draftId: null, slots: {} })]]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

/** The list the server gives, changed by the test as the "restart" happens. */
function server(initial: unknown[]) {
  const state = { feeds: initial, status: 200, calls: 0 };
  const read = vi.fn<ReadFeeds>(() => {
    state.calls += 1;
    return Promise.resolve({
      ok: state.status === 200,
      status: state.status,
      json: () => Promise.resolve({ feeds: state.feeds }),
    });
  });
  return { state, read };
}

function show(read: ReadFeeds) {
  const clients: { options: ChannelOptions; stopped: number }[] = [];
  const store = new Store();
  const createClient = (options: ChannelOptions): ClientLike => {
    const made = { options, stopped: 0 };
    clients.push(made);
    const nothing = (): void => undefined;
    return {
      start: nothing,
      retry: nothing,
      stop: () => {
        made.stopped += 1;
      },
      online: nothing,
      offline: nothing,
    };
  };
  render(
    <App
      serverUrl="https://draft.example"
      storage={store}
      createClient={createClient}
      readFeeds={read}
    />,
  );
  return { clients, store };
}

const pass = (ms: number): Promise<void> =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });

/** Follow the listed draft, give it a board, then have the server say "not found". */
async function followThenLose(_read: ReadFeeds, clients: ReturnType<typeof show>["clients"]) {
  await pass(1000);
  fireEvent.click(screen.getByRole("button", { name: /Work League/ }));
  await pass(0);
  const first = clients[0]!;
  void act(() => {
    first.options.onStatus({ phase: "open" });
    for (const message of demoMessages(demo({ slot: 3 }))) first.options.onMessage(message);
  });
  expect(screen.getByLabelText("Draft clock")).toBeTruthy();
  void act(() => {
    first.options.onStatus({ phase: "stopped", reason: "notFound", detail: "" });
  });
  return first;
}

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("matchingDraft", () => {
  const shape = { leagueName: "Work League", teams: 10 };
  it("wants exactly one other listed draft of the same league and size", () => {
    expect(matchingDraft([feed(SECOND)], shape, FIRST)?.feedId).toBe(SECOND);
    expect(matchingDraft([], shape, FIRST)).toBeNull();
    expect(matchingDraft([feed(SECOND), feed(THIRD)], shape, FIRST)).toBeNull();
    expect(matchingDraft([feed(SECOND, "Other")], shape, FIRST)).toBeNull();
    expect(matchingDraft([feed(SECOND, "Work League", 12)], shape, FIRST)).toBeNull();
    expect(matchingDraft([feed(FIRST)], shape, FIRST)).toBeNull();
    expect(
      matchingDraft([feed(SECOND, null)], { leagueName: null, teams: 10 }, FIRST),
    ).not.toBeNull();
  });
});

describe("after a server restart in an ESPN draft", () => {
  it("is live again on the new feed, on the same team, with no tap", async () => {
    const { state, read } = server([feed(FIRST)]);
    const { clients, store } = show(read);
    const first = await followThenLose(read, clients);
    // The person had chosen team 5 (not the extension's 3).
    state.feeds = [feed(SECOND)];
    expect(screen.queryByText("You're on the clock")).toBeNull();
    expect(screen.getAllByText(/Finding your draft again/).length).toBeGreaterThan(0);
    await pass(REFIND_EVERY_MS + 100);
    expect(clients).toHaveLength(2);
    expect(clients[1]!.options.draftId).toBe(SECOND);
    expect(clients[1]!.options.hello).toMatchObject({ slot: 3, token: TOKEN });
    expect(first.stopped).toBeGreaterThan(0);
    expect(loadRemembered(store).draftId).toBe(SECOND);
    expect(loadRemembered(store).slots[SECOND]).toBe(3);
    const asked = read.mock.calls.length;
    await pass(REFIND_FOR_MS);
    expect(read.mock.calls.length).toBe(asked);
  });

  it("keeps the team the person chose, not the extension's", async () => {
    const { state, read } = server([feed(FIRST)]);
    const { clients } = show(read);
    await followThenLose(read, clients);
    state.feeds = [{ ...feed(SECOND), slot: 9 }];
    await pass(REFIND_EVERY_MS + 100);
    expect(clients[1]!.options.hello).toMatchObject({ slot: 3 });
  });

  it("keeps looking while the list is empty, then switches when the draft is back", async () => {
    const { state, read } = server([feed(FIRST)]);
    const { clients } = show(read);
    await followThenLose(read, clients);
    state.feeds = [];
    await pass(REFIND_EVERY_MS * 3 + 100);
    expect(clients).toHaveLength(1);
    expect(screen.getAllByText(/Finding your draft again/).length).toBeGreaterThan(0);
    state.feeds = [feed(SECOND)];
    await pass(REFIND_EVERY_MS + 100);
    expect(clients).toHaveLength(2);
  });

  it("stops with ESPN words and the list button when two drafts match, and asks no more", async () => {
    const { state, read } = server([feed(FIRST)]);
    const { clients } = show(read);
    await followThenLose(read, clients);
    state.feeds = [feed(SECOND), feed(THIRD)];
    await pass(REFIND_FOR_MS + REFIND_EVERY_MS);
    expect(clients).toHaveLength(1);
    expect(screen.getAllByText(/can't find your ESPN draft/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/sleeper\.com/i)).toBeNull();
    expect(screen.queryByText(/Sleeper/)).toBeNull();
    expect(screen.getByRole("button", { name: "Open the draft list" })).toBeTruthy();
    const asked = read.mock.calls.length;
    await pass(REFIND_FOR_MS);
    expect(read.mock.calls.length).toBe(asked);
    expect(screen.queryByText("You're on the clock")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Open the draft list" }));
    expect(screen.getByRole("button", { name: "Follow the draft" })).toBeTruthy();
  });

  it("stops at once when the server will not take the key", async () => {
    const { state, read } = server([feed(FIRST)]);
    const { clients } = show(read);
    await followThenLose(read, clients);
    state.status = 401;
    await pass(REFIND_EVERY_MS + 100);
    const asked = read.mock.calls.length;
    await pass(REFIND_EVERY_MS * 5);
    expect(read.mock.calls.length).toBe(asked);
    expect(screen.getAllByText(/can't find your ESPN draft/).length).toBeGreaterThan(0);
  });

  it("asks no more once the person leaves for the settings", async () => {
    const { read } = server([feed(FIRST)]);
    const { clients } = show(read);
    await followThenLose(read, clients);
    await pass(REFIND_EVERY_MS + 100);
    fireEvent.click(screen.getByRole("button", { name: "Your drafts" }));
    const asked = read.mock.calls.length;
    await pass(REFIND_FOR_MS);
    // Only the setup page's own list asks now (every 15 s), not the search every 3.
    expect(read.mock.calls.length - asked).toBeLessThanOrEqual(
      Math.ceil(REFIND_FOR_MS / 15_000) + 1,
    );
  });
});

describe("a read that is hanging", () => {
  /** A feeds read that never answers; it fails when its signal is aborted. */
  function hanging() {
    const signals: AbortSignal[] = [];
    const read = vi.fn<ReadFeeds>(
      (_url, init) =>
        new Promise((_resolve, reject) => {
          signals.push(init.signal);
          init.signal.addEventListener("abort", () => reject(new Error("aborted")));
        }),
    );
    return { read, signals };
  }

  /** Start by listing a draft (answered), then switch to the hanging read. */
  async function lostWith(read: ReadFeeds) {
    const first = server([feed(FIRST)]);
    let current: ReadFeeds = first.read;
    const { clients } = show((url, init) => current(url, init));
    await followThenLose(read, clients);
    current = read;
    return clients;
  }

  it("is given up on after the request time, and the next look follows", async () => {
    const { read, signals } = hanging();
    await lostWith(read);
    await pass(REFIND_EVERY_MS + 10);
    expect(signals).toHaveLength(1);
    expect(signals[0]!.aborted).toBe(false);
    await pass(REQUEST_MS + 10);
    expect(signals[0]!.aborted).toBe(true);
    await pass(REFIND_EVERY_MS + 10);
    expect(signals).toHaveLength(2);
  });

  it("is aborted when the page is closed", async () => {
    const { read, signals } = hanging();
    await lostWith(read);
    await pass(REFIND_EVERY_MS + 10);
    expect(signals[0]!.aborted).toBe(false);
    cleanup();
    await pass(100); // preact runs effect cleanups a moment after unmounting
    expect(signals[0]!.aborted).toBe(true);
  });
});

describe("a draft that is not followed any more", () => {
  it("shows no amber clock for a Sleeper draft the server can't find", async () => {
    const { read } = server([]);
    const clients: ChannelOptions[] = [];
    render(
      <App
        serverUrl="https://draft.example"
        storage={new Store()}
        draftFromAddress="123"
        readFeeds={read}
        createClient={(options) => {
          clients.push(options);
          const nothing = (): void => undefined;
          return {
            start: nothing,
            retry: nothing,
            stop: nothing,
            online: nothing,
            offline: nothing,
          };
        }}
      />,
    );
    await pass(0);
    const options = clients[0]!;
    void act(() => {
      options.onStatus({ phase: "open" });
      for (const message of demoMessages(demo({ slot: 7 }))) options.onMessage(message);
    });
    void act(() => {
      options.onStatus({ phase: "stopped", reason: "notFound", detail: "" });
    });
    expect(screen.queryByLabelText("Draft clock")).toBeNull();
    expect(screen.getAllByText("Not found").length).toBeGreaterThan(0);
    // Sleeper: no search, today's words.
    expect(screen.queryByText(/Finding your draft again/)).toBeNull();
    expect(read).not.toHaveBeenCalled();
  });
});
