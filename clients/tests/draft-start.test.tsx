/** The Draft page's first screen for a signed-in person (#1194): choose a league first, and a
 * way back when the draft they named can't be found. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { ChannelOptions } from "../src/core/channel";
import { App, type ClientLike, type TextStore } from "../src/dashboard/app";
import { clearDraftFromAddress, withoutDraft } from "../src/dashboard/draft-address";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";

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

function show(store = new Store(), draft?: string) {
  const clients: Client[] = [];
  render(
    <App
      serverUrl="https://draft.example"
      storage={store}
      loadAccount={() => Promise.resolve({ signedIn: true, email: "a@b.test", google: false })}
      createClient={(options) => {
        const client = new Client(options);
        clients.push(client);
        return client;
      }}
      {...(draft === undefined ? {} : { draftFromAddress: draft })}
    />,
  );
  return clients;
}

const choose = (): HTMLElement | null => screen.queryByRole("link", { name: "Choose your league" });

describe("the first screen when signed in", () => {
  it("leads with choosing a league, and makes Follow the draft the plain button", async () => {
    show();
    const link = await screen.findByRole("link", { name: "Choose your league" });
    expect(link.getAttribute("href")).toBe("/app/league/");
    expect(
      screen.getByText(
        "On draft night this page tells you who to take, and who will still be there next time.",
      ),
    ).toBeTruthy();
    expect(screen.queryByText(/Follow a draft from this device/)).toBeNull();
    expect(screen.getAllByRole("link", { name: "Choose your league" })).toHaveLength(1);
  });

  it("never shows it before the saved league has been looked at", async () => {
    const store = new Store();
    saveSetup(store, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: "123456" } });
    show(store);
    // Wait until the page has settled: the signed-in answer and the saved league are in.
    await screen.findByText(/Follow a draft from this device/);
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(choose()).toBeNull();
    expect(screen.getByText(/Follow a draft from this device/)).toBeTruthy();
  });

  it("does not show it to a signed-out visitor", async () => {
    const clients: Client[] = [];
    render(
      <App
        serverUrl="https://draft.example"
        storage={new Store()}
        createClient={(o) => {
          const client = new Client(o);
          clients.push(client);
          return client;
        }}
      />,
    );
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(choose()).toBeNull();
  });
});

describe("a draft that can't be found", () => {
  it("leads back to the link box in one tap, and drops the draft from the address", async () => {
    window.history.replaceState(null, "", "/app/?draft=123456&keep=1");
    const clients = show(new Store(), "123456");
    await waitFor(() => expect(clients).toHaveLength(1));
    clients[0]!.options.onStatus({ phase: "stopped", reason: "notFound", detail: "" });
    const another = await screen.findByRole("button", { name: "Choose another draft" });
    // The way back is the main button; trying again stays, as the plain one.
    expect(another.getAttribute("data-primary")).toBe("true");
    expect(
      screen.getByRole("button", { name: "Try again" }).getAttribute("data-primary"),
    ).toBeNull();
    fireEvent.click(another);
    await screen.findByLabelText("Draft link or number");
    expect(window.location.search).toBe("?keep=1");
    expect(clients).toHaveLength(1); // nothing new connects
  });

  it("offers no such button for other troubles", async () => {
    const clients = show(new Store(), "123456");
    await waitFor(() => expect(clients).toHaveLength(1));
    clients[0]!.options.onStatus({ phase: "stopped", reason: "gaveUp", detail: "" });
    await screen.findByRole("button", { name: "Try again" });
    expect(screen.queryByRole("button", { name: "Choose another draft" })).toBeNull();
  });
});

describe("the draft in the address", () => {
  it("is taken out and nothing else changes", () => {
    expect(withoutDraft("https://x.test/app/?draft=1&a=b#h")).toBe("https://x.test/app/?a=b#h");
    expect(withoutDraft("https://x.test/app/")).toBe("https://x.test/app/");
  });
  it("leaves the history alone when there is nothing to take out", () => {
    const calls: unknown[] = [];
    clearDraftFromAddress(
      { href: "https://x.test/app/" },
      { state: null, replaceState: (...args: unknown[]) => void calls.push(args) },
    );
    expect(calls).toEqual([]);
    clearDraftFromAddress(
      { href: "https://x.test/app/?draft=1" },
      { state: 5, replaceState: (...args: unknown[]) => void calls.push(args) },
    );
    expect(calls).toEqual([[5, "", "https://x.test/app/"]]);
  });
});
