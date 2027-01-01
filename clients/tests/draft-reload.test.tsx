/** A followed draft survives a reload and the Back button (#1218): the draft is in the
 * address, one rule for the page: `?draft=ID` follows at once, plain `/app/` connects to
 * nothing, and leaving for the form takes the draft out. */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ChannelOptions } from "../src/core/channel";
import { App, type ClientLike, type TextStore } from "../src/dashboard/app";
import {
  draftInAddress,
  followInAddress,
  landedInAddress,
  leaveInAddress,
  moveInAddress,
} from "../src/dashboard/draft-address";
import { loadRemembered, saveRemembered } from "../src/dashboard/remembered";
import { demoMessages } from "../src/demo/scenario";
import { demo } from "./helpers";

const ESPN = `espn-${"c".repeat(32)}`;
const KEY = "ontheclock.dashboard.v1";

beforeEach(() => window.history.replaceState(null, "", "/app/"));
afterEach(cleanup);

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

class Client implements ClientLike {
  constructor(readonly options: ChannelOptions) {}
  start(): void {}
  retry(): void {}
  online(): void {}
  offline(): void {}
  stop(): void {}
}

/** What main.tsx does: the page opens knowing its address. */
function open(store: Store) {
  const clients: Client[] = [];
  const draft = new URLSearchParams(window.location.search).get("draft");
  const view = render(
    <App
      serverUrl="https://draft.example"
      storage={store}
      draftFromAddress={draft}
      createClient={(options) => {
        const client = new Client(options);
        clients.push(client);
        return client;
      }}
    />,
  );
  return { clients, ...view };
}

const addressDraft = (): string | null => draftInAddress(window.location.href);

async function popTo(url: string): Promise<void> {
  await act(() => {
    window.history.replaceState(null, "", url);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
}

async function followByHand(draft: string): Promise<void> {
  fireEvent.input(screen.getByLabelText("Draft link or number"), { target: { value: draft } });
  fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
  await screen.findByTestId("otc-panel");
}

describe("a followed draft is in the address", () => {
  it("is put there when following starts, and comes back after a reload with the same team", async () => {
    const store = new Store();
    saveRemembered(store, { token: "", draftId: null, slots: { "4242": 6 } });
    const first = open(store);
    await followByHand("4242");
    expect(addressDraft()).toBe("4242");
    expect(first.clients[0]!.options.hello).toMatchObject({ slot: 6 });
    first.unmount();
    // The page is opened again at the same address.
    const again = open(store);
    await screen.findByTestId("otc-panel");
    expect(again.clients[0]!.options).toMatchObject({ draftId: "4242", hello: { slot: 6 } });
    // It is not put in twice.
    expect(window.location.search).toBe("?draft=4242");
  });

  it("an ESPN draft id in the address is followed too", async () => {
    window.history.replaceState(null, "", `/app/?draft=${ESPN}`);
    const { clients } = open(new Store());
    await screen.findByTestId("otc-panel");
    expect(clients[0]!.options.draftId).toBe(ESPN);
  });

  it("anything else in the address connects to nothing", () => {
    for (const bad of ["not-a-draft", "espn-short", "12ab", ""]) {
      window.history.replaceState(null, "", `/app/?draft=${bad}`);
      const { clients, unmount } = open(new Store());
      expect(clients).toHaveLength(0);
      expect(screen.queryByTestId("otc-panel")).toBeNull();
      unmount();
    }
  });

  it("a fresh visit to the plain address connects to nothing, whatever was followed last", () => {
    const store = new Store();
    saveRemembered(store, { token: "", draftId: "4242", slots: { "4242": 6 } });
    const { clients } = open(store);
    expect(clients).toHaveLength(0);
    expect(screen.getByRole("button", { name: "Follow the draft" })).toBeTruthy();
  });

  it("Back leaves for the form with the draft filled in, and Forward follows it again", async () => {
    const { clients } = open(new Store());
    await followByHand("4242");
    expect(clients).toHaveLength(1);
    await popTo("/app/"); // Back
    const box = await screen.findByLabelText<HTMLInputElement>("Draft link or number");
    expect(box.value).toBe("4242");
    expect(screen.queryByTestId("otc-panel")).toBeNull();
    await popTo("/app/?draft=4242"); // Forward
    await screen.findByTestId("otc-panel");
    expect(clients.at(-1)!.options.draftId).toBe("4242");
  });

  it("the settings button takes the draft out of the address, and a new draft goes back in", async () => {
    open(new Store());
    await followByHand("4242");
    fireEvent.click(screen.getByRole("button", { name: "Your drafts" }));
    await screen.findByLabelText("Draft link or number");
    await waitFor(() => expect(addressDraft()).toBeNull());
    await followByHand("5151");
    expect(addressDraft()).toBe("5151");
  });

  it("never puts the access key in the address", async () => {
    const store = new Store();
    saveRemembered(store, { token: "secret-key-0123456789", draftId: null, slots: {} });
    open(store);
    await followByHand("4242");
    expect(window.location.href).not.toContain("secret");
  });
});

describe("two tabs", () => {
  it("one tab following another draft keeps the other tab's saved team", async () => {
    const store = new Store();
    open(store); // this tab loaded before the other one saved anything
    saveRemembered(store, { token: "", draftId: "111", slots: { "111": 3 } }); // the other tab
    await followByHand("222");
    expect(loadRemembered(store).slots).toEqual({ "111": 3 });
    expect(loadRemembered(store).draftId).toBe("222");
  });
});

describe("saving with what the page held before", () => {
  const base = { token: "", draftId: null };
  const saved = (store: Store) => loadRemembered(store);

  it("keeps entries another tab added, changes only the page's own, newest last", () => {
    const store = new Store();
    saveRemembered(store, { ...base, slots: { "10000000001": 1, "10000000002": 2 } });
    const before = { ...base, slots: { "10000000001": 1, "10000000002": 2 } };
    saveRemembered(store, {
      ...base,
      slots: { "10000000001": 1, "10000000002": 2, "10000000009": 9 },
    }); // another tab
    saveRemembered(store, { ...base, slots: { "10000000001": 5, "10000000002": 2 } }, before); // this page: 1 -> 5
    expect(Object.entries(saved(store).slots)).toEqual([
      ["10000000002", 2],
      ["10000000009", 9],
      ["10000000001", 5],
    ]);
  });

  it("drops an entry only this page removed, and the manager beside it", () => {
    const store = new Store();
    saveRemembered(store, { ...base, slots: { "1": 1, "2": 2 }, managers: { "1": "a", "2": "b" } });
    const before = { ...base, slots: { "1": 1, "2": 2 }, managers: { "1": "a", "2": "b" } };
    saveRemembered(store, { ...base, slots: { "2": 2 }, managers: { "2": "b" } }, before);
    expect(saved(store).slots).toEqual({ "2": 2 });
    expect(saved(store).managers).toEqual({ "2": "b" });
  });

  it("without `previous` writes the page's copy as it did", () => {
    const store = new Store();
    saveRemembered(store, { ...base, slots: { "1": 1 } });
    saveRemembered(store, { ...base, slots: { "2": 2 } });
    expect(JSON.parse(store.data.get(KEY)!).slots).toEqual({ "2": 2 });
  });
});

/** The browser's history as it is: entries of its own, and a step back that lands later. */
function realHistory() {
  const real = window.history;
  const replace = real.replaceState.bind(real);
  const entries: { state: unknown; url: string }[] = [{ state: null, url: window.location.href }];
  let at = 0;
  const show = (state: unknown, url?: string | URL | null): void => {
    replace(state, "", url ?? window.location.href);
    entries[at] = { state, url: window.location.href };
  };
  vi.spyOn(real, "replaceState").mockImplementation((state, _unused, url) => show(state, url));
  vi.spyOn(real, "pushState").mockImplementation((state, _unused, url) => {
    at += 1;
    entries.length = at;
    show(state, url);
  });
  const go = (delta = 0): void => {
    setTimeout(() => {
      const entry = entries[at + delta];
      if (entry === undefined) return;
      at += delta;
      replace(entry.state, "", entry.url);
      window.dispatchEvent(new PopStateEvent("popstate", { state: entry.state }));
    }, 0);
  };
  vi.spyOn(real, "go").mockImplementation(go);
  vi.spyOn(real, "back").mockImplementation(() => go(-1));
  return { entries, at: () => at };
}

/** Time for every step back asked for, and those they ask for, to land. */
const landed = (): Promise<void> =>
  act(async () => {
    for (let i = 0; i < 6; i += 1) await new Promise((resolve) => setTimeout(resolve, 0));
  });

describe("with something open over the draft", () => {
  const MOVED = `espn-${"d".repeat(32)}`;
  const OPEN = { "My team": /My team:/, Find: /Find a player/ };

  async function followed() {
    const store = new Store();
    saveRemembered(store, { token: "", draftId: null, slots: { "4242": 7 } });
    const history = realHistory();
    const page = open(store);
    await followByHand("4242");
    await board(page.clients);
    return { ...page, history, store };
  }

  async function board(clients: Client[]): Promise<void> {
    await act(() => {
      clients.at(-1)!.options.onStatus({ phase: "open" });
      for (const message of demoMessages(demo({ slot: 7 }))) {
        clients.at(-1)!.options.onMessage(message);
      }
    });
  }

  const press = async (name: RegExp): Promise<void> => {
    await act(() => void fireEvent.click(screen.getAllByRole("button", { name })[0]!));
  };

  it.each(Object.entries(OPEN))(
    "%s: a draft that goes on under another id is still that one after Back",
    async (_what, button) => {
      const { clients, history, store } = await followed();
      await press(button);
      expect(history.at()).toBe(2);
      await act(() =>
        clients.at(-1)!.options.onMessage({ type: "moved", draftId: MOVED, slot: 7 }),
      );
      await landed();
      if (history.at() === 2) await act(() => window.history.back());
      await landed();
      expect(history.at()).toBe(1);
      expect(addressDraft()).toBe(MOVED);
      expect(loadRemembered(store).draftId).toBe(MOVED);
      expect(clients.map((c) => c.options.draftId)).toEqual(["4242", MOVED]);
      // One more Back leaves the draft.
      await act(() => window.history.back());
      await landed();
      expect(screen.getByLabelText("Draft link or number")).toBeTruthy();
    },
  );

  it.each(Object.entries(OPEN))(
    "%s: after a reload the first tap on Your drafts leaves",
    async (_what, button) => {
      const { unmount, history, store } = await followed();
      await press(button);
      expect(history.at()).toBe(2);
      // A reload: the page is gone with all it knew, and its entries stay.
      vi.mocked(window.history.back).mockImplementationOnce(() => undefined);
      unmount();
      window.dispatchEvent(new PopStateEvent("popstate"));
      expect(history.at()).toBe(2);
      const again = open(store);
      await board(again.clients);
      await press(/^Your drafts$/);
      await landed();
      expect(screen.getByLabelText("Draft link or number")).toBeTruthy();
      expect([history.at(), addressDraft()]).toEqual([0, null]);
    },
  );
});

describe("the address helpers", () => {
  const history = () => {
    const calls: string[] = [];
    const value = {
      state: null as unknown,
      pushState: (state: unknown, _t: string, url: string) => {
        value.state = state;
        calls.push(`push ${url}`);
      },
      replaceState: (_s: unknown, _t: string, url: string) => void calls.push(`replace ${url}`),
      back: () => void calls.push("back"),
    };
    return { value, calls };
  };

  it("pushes once, not when the address has the draft already", () => {
    const { value, calls } = history();
    followInAddress({ href: "https://x.test/app/" }, value, "42");
    followInAddress({ href: "https://x.test/app/?draft=42" }, value, "42");
    expect(calls).toEqual(["push https://x.test/app/?draft=42"]);
  });

  it("goes back a step when following added one, else cleans the address", () => {
    const { value, calls } = history();
    expect(leaveInAddress({ href: "https://x.test/app/?draft=42" }, value)).toBe(false);
    followInAddress({ href: "https://x.test/app/" }, value, "42");
    expect(leaveInAddress({ href: "https://x.test/app/?draft=42" }, value)).toBe(true);
    expect(calls).toEqual([
      "replace https://x.test/app/",
      "push https://x.test/app/?draft=42",
      "back",
    ]);
  });

  it("knows a draft by its newest id, until an older one is followed by choice", () => {
    const { value, calls } = history();
    const at = (id: string) => ({ href: `https://x.test/app/?draft=${id}` });
    moveInAddress(at("1"), value, "2");
    moveInAddress(at("2"), value, "3");
    expect(landedInAddress(at("1"), value)).toBe("3");
    expect(calls.at(-1)).toBe("replace https://x.test/app/?draft=3");
    expect(landedInAddress(at("9"), value)).toBe("9");
    expect(landedInAddress({ href: "https://x.test/app/" }, value)).toBeNull();
    followInAddress({ href: "https://x.test/app/" }, value, "1");
    expect(landedInAddress(at("1"), value)).toBe("1");
    // Back to an id it had before: that one is in use again, and nothing goes in circles.
    moveInAddress(at("3"), value, "2");
    expect(landedInAddress(at("3"), value)).toBe("2");
    expect(landedInAddress(at("2"), value)).toBe("2");
  });
});
