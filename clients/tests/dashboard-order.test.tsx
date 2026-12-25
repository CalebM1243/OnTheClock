/** The phone page keeps the person on their own team when the draft order changes (#1212):
 * the manager in the chosen column is remembered, and the page follows them. */
import { act, cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ChannelOptions } from "../src/core/channel";
import type { ChannelMessage } from "../src/core/messages";
import { demoMessages } from "../src/demo/scenario";
import { App, saveRemembered, type ClientLike, type TextStore } from "../src/dashboard/app";
import { loadRemembered } from "../src/dashboard/remembered";
import { demo } from "./helpers";

const DRAFT = "9001";
const KEY = "ontheclock.dashboard.v1";

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
  get saved(): { slots: Record<string, number>; managers?: Record<string, string> } {
    return JSON.parse(this.data.get(KEY) ?? "null");
  }
}

class Client implements ClientLike {
  constructor(readonly options: ChannelOptions) {}
  start(): void {}
  retry(): void {}
  online(): void {}
  offline(): void {}
  stop(): void {}
  say(message: ChannelMessage): void {
    this.options.onStatus({ phase: "open" });
    this.options.onMessage(message);
  }
}

/** A live board with the given order (column -> manager id). */
function board(order: Record<string, string>): ChannelMessage {
  const live = demoMessages(demo()).find((m) => m.type === "live")!;
  const context = { ...live.snapshot.context, slotToManagerId: order };
  return { ...live, snapshot: { ...live.snapshot, context } };
}

function follow(saved: object) {
  const storage = new Store();
  saveRemembered(storage, { token: "", draftId: DRAFT, ...saved } as never);
  const clients: Client[] = [];
  render(
    <App
      serverUrl="https://draft.example"
      storage={storage}
      draftFromAddress={DRAFT}
      createClient={(options) => {
        const client = new Client(options);
        clients.push(client);
        return client;
      }}
    />,
  );
  const last = (): Client => clients.at(-1)!;
  const hello = (): unknown => (last().options.hello as { slot?: number | null }).slot;
  return { storage, clients, last, hello };
}

describe("the phone page follows the team when the draft order changes", () => {
  it("learns who holds the column, then moves with them and says so once", async () => {
    const { storage, last, hello } = follow({ slots: { [DRAFT]: 3 } });
    expect(hello()).toBe(3);
    await act(() => {
      last().say(board({ "3": "mine", "10": "other" }));
    });
    await waitFor(() => expect(storage.saved.managers).toEqual({ [DRAFT]: "mine" }));
    await act(() => {
      last().say(board({ "10": "mine", "3": "other" }));
    });
    await waitFor(() => expect(storage.saved.slots).toEqual({ [DRAFT]: 10 }));
    // The channel is opened again for the new column.
    await waitFor(() => expect(hello()).toBe(10));
    last().say(board({ "10": "mine", "3": "other" }));
    expect(await screen.findAllByText(/first pick is now 1\.10/)).toHaveLength(1);
    expect(storage.saved.managers).toEqual({ [DRAFT]: "mine" });
  });

  it("uses the manager saved earlier when the order changed while the page was closed", async () => {
    const { storage, last, hello } = follow({
      slots: { [DRAFT]: 3 },
      managers: { [DRAFT]: "mine" },
    });
    await act(() => {
      last().say(board({ "10": "mine", "3": "other" }));
    });
    await waitFor(() => expect(hello()).toBe(10));
    expect(storage.saved.slots).toEqual({ [DRAFT]: 10 });
  });

  it("follows two reshuffles in a row", async () => {
    const { last, hello } = follow({ slots: { [DRAFT]: 3 }, managers: { [DRAFT]: "mine" } });
    await act(() => {
      last().say(board({ "10": "mine", "3": "other" }));
    });
    await waitFor(() => expect(hello()).toBe(10));
    await act(() => {
      last().say(board({ "2": "mine", "10": "other" }));
    });
    await waitFor(() => expect(hello()).toBe(2));
  });

  it("asks for the team again when the manager has left the draft", async () => {
    const { storage, last, hello } = follow({
      slots: { [DRAFT]: 3 },
      managers: { [DRAFT]: "mine" },
    });
    await act(() => {
      last().say(board({ "3": "other" }));
    });
    await waitFor(() => expect(hello()).toBeUndefined());
    expect(storage.saved.slots).toEqual({});
    expect(storage.saved.managers).toBeUndefined();
    expect((await screen.findAllByText(/no longer in this draft/)).length).toBeGreaterThan(0);
  });

  it("leaves a team alone while no draft order is placed", async () => {
    const { storage, last } = follow({ slots: { [DRAFT]: 3 } });
    await act(() => {
      last().say(board({}));
    });
    expect(storage.saved.slots).toEqual({ [DRAFT]: 3 });
    expect(storage.saved.managers).toBeUndefined();
  });
});

describe("another tab's found teams", () => {
  it("stay found when this tab saves", () => {
    const storage = new Map<string, string>();
    const store = {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => void storage.set(key, value),
    };
    const before = { token: "", draftId: "8001", slots: { "8001": 3 } };
    saveRemembered(store, before);
    // Another tab finds its own team.
    const other = { ...before, slots: { "8001": 3, "8002": 5 }, looked: ["8002"] };
    saveRemembered(store, other, before);
    const mine = { ...before, slots: { "8001": 4 } };
    saveRemembered(store, mine, before);
    expect(loadRemembered(store).looked).toEqual(["8002"]);
    // A team this tab chose by hand is no longer a found one.
    saveRemembered(store, { ...other, slots: { "8001": 4, "8002": 6 }, looked: [] }, other);
    expect(loadRemembered(store).looked).toBeUndefined();
  });
});
