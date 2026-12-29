import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ChannelOptions } from "../src/core/channel";
import type { FetchLike } from "../src/core/presence";
import { demoAuctionMessages, demoMessages } from "../src/demo/scenario";
import {
  App,
  OPTIONS_PER_ADVICE,
  PLAYERS_PER_REPORT,
  loadRemembered,
  saveRemembered,
  signInHref,
  type Account,
  type ClientLike,
  type TextStore,
} from "../src/dashboard/app";
import { demo } from "./helpers";

afterEach(cleanup);

const KEY = "ontheclock.dashboard.v1";
const TOKEN = "dashboard-token-0123456789";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  fail = false;

  getItem(key: string): string | null {
    if (this.fail) throw new Error("storage is off");
    return this.data.get(key) ?? null;
  }

  setItem(key: string, value: string): void {
    if (this.fail) throw new Error("storage is full");
    this.data.set(key, value);
  }

  get saved(): unknown {
    return JSON.parse(this.data.get(KEY) ?? "null");
  }
}

class Client implements ClientLike {
  started = 0;
  retried = 0;
  stopped = 0;
  onlines = 0;

  constructor(readonly options: ChannelOptions) {}

  start(): void {
    this.started += 1;
  }

  retry(): void {
    this.retried += 1;
  }
  offlines = 0;
  offline(): void {
    this.offlines += 1;
  }
  online(): void {
    this.onlines += 1;
  }

  stop(): void {
    this.stopped += 1;
  }

  /** The server answers, as it would for the demo draft. */
  feed(options = {}): void {
    this.options.onStatus({ phase: "open" });
    for (const message of demoMessages(demo(options))) this.options.onMessage(message);
  }
}

function show(
  extra: {
    draftFromAddress?: string | null;
    store?: Store;
    refuse?: string;
    serverUrl?: string;
    fetch?: FetchLike;
  } = {},
) {
  const store = extra.store ?? new Store();
  const clients: Client[] = [];
  const createClient = (options: ChannelOptions): ClientLike => {
    if (extra.refuse !== undefined) throw new Error(extra.refuse);
    const client = new Client(options);
    clients.push(client);
    return client;
  };
  const result = render(
    <App
      serverUrl={extra.serverUrl ?? "https://draft.example"}
      storage={store}
      createClient={createClient}
      {...(extra.fetch === undefined ? {} : { fetch: extra.fetch })}
      {...(extra.draftFromAddress === undefined
        ? {}
        : { draftFromAddress: extra.draftFromAddress })}
    />,
  );
  const last = (): Client => {
    const client = clients.at(-1);
    if (client === undefined) throw new Error("no client yet");
    return client;
  };
  return { ...result, store, clients, last };
}

function fill(label: string, value: string): void {
  fireEvent.input(screen.getByLabelText(label, { exact: false }), { target: { value } });
}

async function follow(draft: string, token = TOKEN): Promise<void> {
  fill("Draft link or number", draft);
  fill("Access key", token);
  fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
  await screen.findByTestId("otc-panel");
}

describe("what the dashboard remembers", () => {
  it("is nothing when nothing, or nonsense, was stored", () => {
    const empty = { token: "", draftId: null, slots: {} };
    const store = new Store();
    expect(loadRemembered(store)).toEqual(empty);
    for (const text of ["", "{", "null", "7", '"text"', "[]"]) {
      store.data.set(KEY, text);
      expect(loadRemembered(store), text).toEqual(empty);
    }
    store.fail = true;
    expect(loadRemembered(store)).toEqual(empty);
  });

  it("keeps only what it could have written itself", () => {
    const store = new Store();
    store.data.set(
      KEY,
      JSON.stringify({
        token: "t".repeat(513),
        draftId: "https://example.com/draft/nfl/1",
        slots: { 123: 4, 124: 0, 125: 65, 126: 2.5, 127: "3", "x/y": 3, 128: 64 },
        extra: true,
      }),
    );
    expect(loadRemembered(store)).toEqual({ token: "", draftId: null, slots: { 123: 4, 128: 64 } });
    store.data.set(KEY, JSON.stringify({ token: 5, draftId: 123, slots: [1, 2] }));
    expect(loadRemembered(store)).toEqual({ token: "", draftId: null, slots: {} });
    store.data.set(KEY, JSON.stringify({ token: TOKEN, draftId: "123", slots: null }));
    expect(loadRemembered(store)).toEqual({ token: TOKEN, draftId: "123", slots: {} });
  });

  it("remembers the teams of the latest fifty drafts, and survives a store that refuses", () => {
    const store = new Store();
    const slots = Object.fromEntries(Array.from({ length: 60 }, (_, i) => [`9${i + 100}`, 3]));
    saveRemembered(store, { token: TOKEN, draftId: "9100", slots });
    const back = loadRemembered(store);
    expect(Object.keys(back.slots)).toHaveLength(50);
    expect(back.slots["9100"]).toBeUndefined();
    expect(back.slots["9159"]).toBe(3);
    store.fail = true;
    expect(() => saveRemembered(store, back)).not.toThrow();
  });
});

describe("the drafts whose team the page found", () => {
  it("are kept with their team, and nothing else is kept as one", () => {
    const store = new Store();
    saveRemembered(store, {
      token: TOKEN,
      draftId: null,
      slots: { 123: 4, 124: 5 },
      looked: ["123", "999", "../x", `espn-${"a".repeat(32)}`],
    });
    expect(loadRemembered(store)).toEqual({
      token: TOKEN,
      draftId: null,
      slots: { 123: 4, 124: 5 },
      looked: ["123"],
    });
    store.data.set(KEY, JSON.stringify({ token: TOKEN, slots: { 123: 4 }, looked: "123" }));
    expect(loadRemembered(store)).toEqual({ token: TOKEN, draftId: null, slots: { 123: 4 } });
    store.data.set(KEY, JSON.stringify({ token: TOKEN, slots: {}, looked: ["123"] }));
    expect(loadRemembered(store).looked).toBeUndefined();
  });
});

describe("the dashboard", () => {
  it("asks for a draft first, and says what is wrong with one that is not", () => {
    const { clients } = show();
    fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
    expect(screen.getByRole("alert").textContent).toContain("That is not a Sleeper draft.");
    fill("Draft link or number", "https://example.com/draft/nfl/1");
    fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
    expect(screen.getByRole("alert")).toBeTruthy();
    fill("Draft link or number", "123");
    fill("Access key", "t".repeat(513));
    fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
    expect(screen.getByRole("alert").textContent).toContain("too long");
    expect(clients).toHaveLength(0);
  });

  it("links to the privacy notice from the footer of the setup page", () => {
    show();
    const link = screen.getByRole("link", { name: "Privacy" });
    expect(link.getAttribute("href")).toBe("/app/privacy/");
  });

  it("has the menu and footer, and only three links of its own under the form", () => {
    show();
    expect(screen.getByRole("navigation", { name: "Handcuff pages" })).toBeTruthy();
    expect(screen.getByRole("contentinfo")).toBeTruthy();
    const form = document.querySelector("form.otd-setup") as HTMLElement;
    expect([...form.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toEqual([
      "/app/league/",
      "/app/board/",
      "/app/practice/",
    ]);
  });

  it("follows a pasted draft link: the board first, then the chosen team's advice", async () => {
    const { store, clients, last } = show();
    await follow(" https://sleeper.com/draft/nfl/123?ftue=1 ", `  ${TOKEN} `);
    expect(clients).toHaveLength(1);
    expect(last().started).toBe(1);
    expect(last().options).toMatchObject({
      baseUrl: "https://draft.example",
      draftId: "123",
      hello: { token: TOKEN },
    });
    expect(store.saved).toEqual({ token: TOKEN, draftId: "123", slots: {} });

    last().feed({ slot: null });
    fireEvent.click(await screen.findByText("Which team is yours?"));
    const first = clients[0];
    fireEvent.click(document.querySelectorAll(".otc-picker button")[6] as HTMLButtonElement);
    await waitFor(() => expect(clients).toHaveLength(2));
    expect(first?.stopped).toBe(1);
    expect(last().options.hello).toEqual({
      token: TOKEN,
      slot: 7,
      top: PLAYERS_PER_REPORT,
      advice: true,
      adviceTop: OPTIONS_PER_ADVICE,
      report: true,
    });
    expect(store.saved).toEqual({ token: TOKEN, draftId: "123", slots: { 123: 7 } });

    // The old team's answers are gone until the new ones come.
    expect(screen.queryByText("Best pick now")).toBeNull();
    last().feed();
    expect(await screen.findByText("You're on the clock")).toBeTruthy();
    expect(screen.getByLabelText("Best pick now")).toBeTruthy();
    // The token is nowhere on the page.
    expect(document.body.textContent).not.toContain(TOKEN);
    expect(document.querySelector(`[value="${TOKEN}"]`)).toBeNull();
  });

  it("shows the player on the block in an auction, as the server tells it", async () => {
    const { clients, last } = show();
    await follow("123");
    last().feed({ slot: null });
    fireEvent.click(await screen.findByText("Which team is yours?"));
    fireEvent.click(document.querySelectorAll(".otc-picker button")[6] as HTMLButtonElement);
    await waitFor(() => expect(clients).toHaveLength(2));
    last().options.onStatus({ phase: "open" });
    const messages = demoAuctionMessages(demo({ slot: 7 }));
    for (const message of messages) last().options.onMessage(message);
    await screen.findByText("Worth to you");
    expect(screen.queryByLabelText("On the block")).toBeNull();
    const top = messages[1].advice.auction!.options[0]!;
    const now = Date.now();
    const said = (block: object | null) =>
      last().options.onMessage({
        type: "block",
        block: block as never,
        nominatingSlot: null,
        at: new Date(now - 1_000).toISOString(),
        sentAt: new Date(now).toISOString(),
      });
    said({
      platformId: top.playerId.replace("sleeper:", ""),
      playerKey: top.playerId,
      bid: 4,
      bidderSlot: 3,
      nominatorSlot: 3,
      endsAt: new Date(now + 30_000).toISOString(),
    });
    const card = await screen.findByLabelText("On the block");
    expect(card.textContent).toContain(top.name);
    expect(card.textContent).toContain("$4 high bid by");
    // (The panel last ticked a moment before the word came.)
    expect(card.textContent).toMatch(/0:(29|30|31) left/);
    // Sold: nobody is up until the next nomination.
    said(null);
    await waitFor(() => expect(screen.queryByLabelText("On the block")).toBeNull());
  });

  it("passes on 'Try again', and goes back to the form from the settings button", async () => {
    const { last, clients } = show();
    await follow("123");
    last().options.onStatus({ phase: "stopped", reason: "gaveUp", detail: "" });
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(last().retried).toBe(1);

    fireEvent.click(screen.getByRole("button", { name: "Your drafts" }));
    await screen.findByRole("button", { name: "Follow the draft" });
    expect(last().stopped).toBe(1);
    // The form comes back filled in.
    expect(screen.getByLabelText<HTMLInputElement>("Draft link or number").value).toBe("123");
    fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
    await screen.findByTestId("otc-panel");
    expect(clients).toHaveLength(2);
  });

  it("does not connect by itself for a remembered draft, only for one in the address", async () => {
    const store = new Store();
    saveRemembered(store, { token: TOKEN, draftId: "123", slots: { 123: 2, 456: 5 } });
    const remembered = show({ store });
    expect(screen.getByRole("button", { name: "Follow the draft" })).toBeTruthy();
    expect(remembered.clients).toHaveLength(0);
    cleanup();

    const named = show({ store, draftFromAddress: "456" });
    await screen.findByTestId("otc-panel");
    expect(named.last().options).toMatchObject({
      draftId: "456",
      hello: { token: TOKEN, slot: 5, advice: true },
    });
    cleanup();

    // Nonsense in the address is not followed.
    const bad = show({ store, draftFromAddress: "../admin" });
    expect(screen.getByRole("button", { name: "Follow the draft" })).toBeTruthy();
    expect(bad.clients).toHaveLength(0);
  });

  it("stops the channel when the page goes", async () => {
    const { last, unmount } = show();
    await follow("123");
    const client = last();
    unmount();
    await waitFor(() => expect(client.stopped).toBe(1));
    window.dispatchEvent(new Event("online"));
    document.dispatchEvent(new Event("visibilitychange"));
    expect(client.onlines).toBe(0); // no longer listening
  });

  it("drops the connection at once when the phone says its network is gone", async () => {
    const { last, unmount } = show();
    await follow("123");
    const client = last();
    window.dispatchEvent(new Event("offline"));
    expect(client.offlines).toBe(1);
    unmount();
    await waitFor(() => expect(client.stopped).toBe(1));
    window.dispatchEvent(new Event("offline"));
    expect(client.offlines).toBe(1); // no longer listening
  });

  it("tries at once when the phone changes from Wi-Fi to mobile data", async () => {
    const connection = Object.assign(new EventTarget(), { type: "wifi" }); // (Safari has none)
    Object.defineProperty(navigator, "connection", { value: connection, configurable: true });
    try {
      const { last, unmount } = show();
      await follow("123");
      const client = last();
      connection.dispatchEvent(new Event("change")); // a new guess at its speed
      expect(client.onlines).toBe(0);
      connection.type = "cellular";
      connection.dispatchEvent(new Event("change"));
      expect(client.onlines).toBe(1);
      unmount();
      await waitFor(() => expect(client.stopped).toBe(1));
      connection.type = "wifi";
      connection.dispatchEvent(new Event("change"));
      expect(client.onlines).toBe(1); // no longer listening
    } finally {
      Reflect.deleteProperty(navigator, "connection");
    }
  });

  it("tries at once when the page is looked at again", async () => {
    const { last } = show();
    await follow("123");
    const seen = vi.spyOn(document, "visibilityState", "get");
    try {
      seen.mockReturnValue("hidden");
      document.dispatchEvent(new Event("visibilitychange"));
      expect(last().onlines).toBe(0); // hidden: nothing to do yet
      seen.mockReturnValue("visible");
      document.dispatchEvent(new Event("visibilitychange"));
      expect(last().onlines).toBe(1);
    } finally {
      seen.mockRestore();
    }
  });

  it("keeps the screen on while following, and lets it sleep once the draft is over", async () => {
    const held = new Set<object>();
    const request = vi.fn(() => {
      const sentinel = {
        release: () => {
          held.delete(sentinel);
          return Promise.resolve();
        },
        addEventListener: () => undefined,
      };
      held.add(sentinel);
      return Promise.resolve(sentinel);
    });
    Object.defineProperty(navigator, "wakeLock", { value: { request }, configurable: true });
    try {
      const { last } = show();
      await follow("123");
      await waitFor(() => expect(held.size).toBe(1));
      last().feed({ slot: 7 });
      expect(held.size).toBe(1); // a draft under way: still on
      const [live] = demoMessages(demo({ slot: 7, version: 999 }));
      last().options.onMessage({ ...live, snapshot: { ...live.snapshot, status: "complete" } });
      expect(held.size).toBe(0);
      expect(request).toHaveBeenCalledTimes(1);
    } finally {
      Reflect.deleteProperty(navigator, "wakeLock");
    }
  });

  it("lets the screen sleep when the person leaves the draft", async () => {
    const held = new Set<object>();
    const request = vi.fn(() => {
      const sentinel = {
        release: () => {
          held.delete(sentinel);
          return Promise.resolve();
        },
        addEventListener: () => undefined,
      };
      held.add(sentinel);
      return Promise.resolve(sentinel);
    });
    Object.defineProperty(navigator, "wakeLock", { value: { request }, configurable: true });
    try {
      show();
      await follow("123");
      await waitFor(() => expect(held.size).toBe(1));
      fireEvent.click(screen.getByRole("button", { name: "Your drafts" }));
      await screen.findByRole("button", { name: "Follow the draft" });
      expect(held.size).toBe(0);
    } finally {
      Reflect.deleteProperty(navigator, "wakeLock");
    }
  });

  it("tries at once when the phone's network comes back", async () => {
    const { last } = show();
    await follow("123");
    window.dispatchEvent(new Event("online"));
    expect(last().onlines).toBe(1);
  });

  it("says so when the connection cannot be set up at all", async () => {
    show({ refuse: "The server address is not usable." });
    fill("Draft link or number", "123");
    fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
    expect(
      await screen.findByText("The server address is not usable.", { exact: false }),
    ).toBeTruthy();
  });

  it("sends the token nowhere from a page opened over plain http, except on this computer", async () => {
    const plain = show({ serverUrl: "http://draft.example" });
    fill("Draft link or number", "123");
    fill("Access key", TOKEN);
    fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
    expect(await screen.findByText("must be opened over https://", { exact: false })).toBeTruthy();
    expect(plain.clients).toHaveLength(0);
    cleanup();

    const local = show({ serverUrl: "http://127.0.0.1:8000" });
    await follow("123");
    expect(local.clients).toHaveLength(1);
  });

  /** The byes, the person's draft plan and their notes on leaguemates are read as a draft
   * opens: not what these two are about. */
  const notByes =
    (send: FetchLike): FetchLike =>
    (url, init) =>
      ["/nfl/byes", "/api/v1/plans/", "/api/v1/mate-notes/"].some((path) => url.includes(path))
        ? Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) })
        : send(url, init);

  it("sends the person's word on a team with the token, and shows the answer", async () => {
    let answer: (teams: unknown) => void = () => undefined;
    const fetch = vi.fn<FetchLike>(
      () =>
        new Promise((resolve) => {
          answer = (body) => resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
        }),
    );
    const { last } = show({ fetch: notByes(fetch) });
    await follow("123");
    last().feed({ slot: null });
    await screen.findByText("Which team is yours?");
    fireEvent.click(document.querySelectorAll(".otc-picker button")[6] as HTMLButtonElement);
    await waitFor(() => expect(last().options.hello).toMatchObject({ slot: 7 }));
    last().feed({ picksMade: 26 });
    fireEvent.click(await screen.findByRole("tab", { name: "Opponents" }));
    fireEvent.click(
      await screen.findByRole("button", { name: /^Who picks for Screen Pass Society:/ }),
    );
    const group = screen.getByRole("radiogroup", { name: "Who picks for Screen Pass Society" });
    fireEvent.click(within(group).getByRole("radio", { name: "Here" }));
    const [url, init] = fetch.mock.calls[0]!;
    expect(url).toBe("https://draft.example/api/v1/sleeper/drafts/123/presence?slot=9");
    expect(init.headers.Authorization).toBe(`Bearer ${TOKEN}`);
    answer({ teams: [{ slot: 9, presence: "present" }] });
    // The answer is in: the switch closes, and the button says the word.
    await waitFor(() => expect(screen.queryByRole("radiogroup")).toBeNull());
    expect(
      screen.getByRole("button", { name: /^Who picks for Screen Pass Society:/ }).textContent,
    ).toContain("Here");
  });

  it("drops an answer about a team it has since left", async () => {
    let answer: () => void = () => undefined;
    const fetch = vi.fn<FetchLike>(
      () =>
        new Promise((resolve) => {
          answer = () =>
            resolve({
              ok: true,
              status: 200,
              json: () => Promise.resolve({ teams: [{ slot: 9, presence: "present" }] }),
            });
        }),
    );
    const { last } = show({ fetch: notByes(fetch) });
    await follow("123");
    last().feed({ slot: null });
    await screen.findByText("Which team is yours?");
    fireEvent.click(document.querySelectorAll(".otc-picker button")[6] as HTMLButtonElement);
    await waitFor(() => expect(last().options.hello).toMatchObject({ slot: 7 }));
    last().feed({ picksMade: 26 });
    fireEvent.click(await screen.findByRole("tab", { name: "Opponents" }));
    fireEvent.click(
      await screen.findByRole("button", { name: /^Who picks for Screen Pass Society:/ }),
    );
    const group = screen.getByRole("radiogroup", { name: "Who picks for Screen Pass Society" });
    fireEvent.click(within(group).getByRole("radio", { name: "Here" }));
    // The person picks another team before the answer comes: it is about the old one.
    fireEvent.click(screen.getByRole("button", { name: /My team:/ }));
    fireEvent.click(screen.getByRole("button", { name: "Not my team?" }));
    fireEvent.click(screen.getByRole("button", { name: /Fourth and Long/ }));
    await waitFor(() => expect(last().options.hello).toMatchObject({ slot: 4 }));
    last().feed({ picksMade: 26, slot: 4 });
    answer();
    await new Promise((resolve) => setTimeout(resolve, 0));
    const who = await screen.findByRole("button", { name: /^Who picks for Screen Pass Society:/ });
    expect(who.textContent).not.toContain("Here");
    if (who.getAttribute("aria-expanded") === "false") fireEvent.click(who);
    const now = screen.getByRole("radiogroup", { name: "Who picks for Screen Pass Society" });
    expect(within(now).getByRole("radio", { name: "Auto" }).getAttribute("aria-checked")).toBe(
      "true",
    );
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe("signing in", () => {
  function signedIn(account: Account, extra: { signOut?: () => Promise<void> } = {}) {
    const store = new Store();
    const clients: Client[] = [];
    render(
      <App
        serverUrl="https://draft.example"
        storage={store}
        createClient={(options) => {
          const client = new Client(options);
          clients.push(client);
          return client;
        }}
        loadAccount={() => Promise.resolve(account)}
        {...extra}
      />,
    );
    return { store, clients };
  }

  it("offers Google sign-in, coming back to the draft, with a key as the other way", async () => {
    signedIn({ google: true, signedIn: false, email: null });
    const link = await screen.findByRole("link", { name: "Sign in with Google" });
    expect(link.getAttribute("href")).toBe("/auth/google/start?next=%2Fapp%2F");
    fill("Draft link or number", "https://sleeper.com/draft/nfl/123");
    expect(link.getAttribute("href")).toBe("/auth/google/start?next=%2Fapp%2F%3Fdraft%3D123");
    expect(screen.getByText("Use an access key instead")).toBeTruthy();
    expect(screen.getByLabelText("Access key", { exact: false })).toBeTruthy();
  });

  it("follows a draft signed in, with no token in the hello and no key field", async () => {
    const { clients, store } = signedIn({
      google: true,
      signedIn: true,
      email: "friend@example.com",
    });
    await screen.findByRole("link", { name: "Get ready for a draft" });
    await settleAll();
    // Account names who is signed in and has the way out: this page doesn't repeat it (#1832).
    expect(screen.queryByText("friend@example.com")).toBeNull();
    expect(screen.queryByText(/Signed in as/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
    expect(screen.queryByLabelText("Access key", { exact: false })).toBeNull();
    fill("Draft link or number", "123");
    fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
    await screen.findByTestId("otc-panel");
    expect(clients[0]?.options.hello).toEqual({ token: "", report: true });
    expect(store.saved).toMatchObject({ token: "" });
  });

  it("signs out at the server and offers the way in again, where the session isn't Google's", async () => {
    const signOut = vi.fn(() => Promise.resolve());
    signedIn({ google: false, signedIn: true, email: "friend@example.com" }, { signOut });
    expect(await screen.findByText("friend@example.com")).toBeTruthy();
    const button = await screen.findByRole("button", { name: "Sign out" });
    // Nothing has failed: the line names the person and the way out, with no warning.
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByText(/still signed in/)).toBeNull();
    button.focus();
    fireEvent.click(button);
    expect(await screen.findByLabelText("Access key", { exact: false })).toBeTruthy();
    // The button is gone, so the keyboard goes on from the page's heading.
    await waitFor(() => expect(document.activeElement?.tagName).toBe("H1"));
    expect(signOut).toHaveBeenCalledOnce();
  });

  it("stays signed in, and says why, when the server never heard the sign-out", async () => {
    const signOut = () => Promise.reject(new TypeError("offline"));
    signedIn({ google: false, signedIn: true, email: "friend@example.com" }, { signOut });
    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    expect((await screen.findByRole("alert")).textContent).toContain("still signed in");
    expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
  });

  it("clears the saved setup on sign out", async () => {
    const { store } = signedIn(
      { google: false, signedIn: true, email: "friend@example.com" },
      { signOut: () => Promise.resolve() },
    );
    store.setItem("ontheclock.setup.v1", '{"teams":12}');
    store.setItem("ontheclock.league.espn.v1", "424242");
    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    await screen.findByLabelText("Access key", { exact: false });
    expect(store.getItem("ontheclock.setup.v1") ?? "").toBe("");
    expect(store.getItem("ontheclock.league.espn.v1") ?? "").toBe("");
  });

  it("forgets the key and drafts in the page too, not only in storage", async () => {
    const store = new Store();
    store.setItem(
      "ontheclock.dashboard.v1",
      JSON.stringify({ token: "otc_the-first-persons-key", draftId: "123", slots: { "123": 4 } }),
    );
    render(
      <App
        serverUrl="https://draft.example"
        storage={store}
        loadAccount={() =>
          Promise.resolve({ google: false, signedIn: true, email: "a@example.com" })
        }
        signOut={() => Promise.resolve()}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    await waitFor(() =>
      expect(screen.getByLabelText<HTMLInputElement>("Access key", { exact: false }).value).toBe(
        "",
      ),
    );
    expect(screen.getByLabelText<HTMLInputElement>("Draft link or number").value).toBe("");
    expect(store.getItem("ontheclock.dashboard.v1") ?? "").not.toContain("otc_");
  });

  it("asks for a key on a server without Google, or one that can't say", async () => {
    signedIn({ google: false, signedIn: false, email: null });
    await waitFor(() => expect(screen.getByLabelText("Access key", { exact: false })).toBeTruthy());
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
    cleanup();
    render(
      <App
        serverUrl="https://draft.example"
        storage={new Store()}
        loadAccount={() => Promise.reject(new Error("offline"))}
      />,
    );
    await settleAll();
    expect(screen.getByLabelText("Access key", { exact: false })).toBeTruthy();
  });

  it("builds sign-in links that only come back to this page", () => {
    expect(signInHref(null)).toBe("/auth/google/start?next=%2Fapp%2F");
    expect(signInHref("42")).toBe("/auth/google/start?next=%2Fapp%2F%3Fdraft%3D42");
    // A league that was pasted comes back into the box; a draft still wins.
    expect(signInHref(null, "1180208371531350016")).toBe(
      "/auth/google/start?next=%2Fapp%2F%3Fpaste%3D1180208371531350016",
    );
    expect(signInHref("42", "1180208371531350016")).toBe(signInHref("42"));
  });
});

async function settleAll(): Promise<void> {
  for (let i = 0; i < 10; i += 1) await Promise.resolve();
}
