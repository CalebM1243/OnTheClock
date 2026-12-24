/** A followed draft of the league chosen on the League page opens on the person's own
 * team (#1067): the saved username's seat is asked of our server beside the follow. */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ChannelOptions } from "../src/core/channel";
import { demoMessages } from "../src/demo/scenario";
import {
  App,
  SEAT_WAIT_MS,
  saveRemembered,
  type ClientLike,
  type TextStore,
} from "../src/dashboard/app";
import type { ReadFeeds } from "../src/dashboard/espn-drafts";
import type { ReadLeague } from "../src/dashboard/league-draft";
import type { SleeperLeagueRead } from "../src/league/draft-state";
import { demo } from "./helpers";

const LEAGUE = "1180208371531350016";
const USER = "me_user";
const TOKEN = "dashboard-token-0123456789";
const DRAFT = "9001";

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
  get saved(): { slots: Record<string, number> } {
    return JSON.parse(this.data.get("ontheclock.dashboard.v1") ?? "null");
  }
}

class Client implements ClientLike {
  stopped = 0;
  constructor(readonly options: ChannelOptions) {}
  start(): void {}
  retry(): void {}
  online(): void {}
  offline(): void {}
  stop(): void {
    this.stopped += 1;
  }
  feed(options = {}): void {
    this.options.onStatus({ phase: "open" });
    for (const message of demoMessages(demo(options))) this.options.onMessage(message);
  }
}

const read = (draftSlot: number | null, draftId: string | null = DRAFT): SleeperLeagueRead => ({
  state: { kind: "pre-draft", draftId },
  name: "Office",
  draftSlot,
});

function show(
  readLeague: ReadLeague | undefined,
  extra: {
    store?: Store;
    draft?: string | null;
    league?: boolean;
    readFeeds?: ReadFeeds;
  } = {},
) {
  const store = extra.store ?? new Store();
  const clients: Client[] = [];
  const result = render(
    <App
      serverUrl="https://draft.example"
      storage={store}
      createClient={(options) => {
        const client = new Client(options);
        clients.push(client);
        return client;
      }}
      draftFromAddress={extra.draft === undefined ? DRAFT : extra.draft}
      {...(extra.league === false ? {} : { leagueId: LEAGUE, leagueUser: USER })}
      {...(readLeague === undefined ? {} : { readLeague })}
      {...(extra.readFeeds === undefined ? {} : { readFeeds: extra.readFeeds })}
    />,
  );
  const last = (): Client => {
    const client = clients.at(-1);
    if (client === undefined) throw new Error("no client yet");
    return client;
  };
  return { ...result, store, clients, last };
}

const withToken = (): Store => {
  const store = new Store();
  saveRemembered(store, { token: TOKEN, draftId: null, slots: {} });
  return store;
};

describe("a followed draft opens on the person's own team", () => {
  it("takes the seat the server names, asking with the saved username", async () => {
    const readLeague = vi.fn<ReadLeague>(() => Promise.resolve(read(7)));
    const { store, clients, last } = show(readLeague, { store: withToken() });
    // The follow has started at once, as it always did.
    expect(clients[0]?.options.hello).toMatchObject({ token: TOKEN });
    expect(readLeague).toHaveBeenCalledWith(LEAGUE, TOKEN, USER);
    await waitFor(() => expect(store.saved.slots).toEqual({ [DRAFT]: 7 }));
    // The restart is an effect after the draw: wait for it, not for the draw.
    await waitFor(() => expect(clients[0]?.stopped).toBe(1));
    expect(last().options.hello).toMatchObject({ slot: 7, advice: true });
    last().feed();
    expect(await screen.findByText("You're on the clock")).toBeTruthy();
    expect(screen.queryByText("Which team is yours?")).toBeNull();
  });

  it("says it is finding the team, with no team to tap, until the answer comes", async () => {
    let answer: (value: SleeperLeagueRead | null) => void = () => undefined;
    const readLeague: ReadLeague = () => new Promise((resolve) => (answer = resolve));
    const { last, store } = show(readLeague, { store: withToken() });
    last().feed({ slot: null });
    expect(await screen.findByText("Finding your team…")).toBeTruthy();
    expect(screen.queryByText("Which team is yours?")).toBeNull();
    await act(() => {
      answer(read(4));
      return Promise.resolve();
    });
    await waitFor(() => expect(store.saved.slots).toEqual({ [DRAFT]: 4 }));
    expect(screen.queryByText("Finding your team…")).toBeNull();
  });

  it("works from the Follow button too, not only from the address", async () => {
    const readLeague = vi.fn<ReadLeague>(() => Promise.resolve(read(9)));
    const store = withToken();
    const { last } = show(readLeague, { store, draft: null });
    fireEvent.click(await screen.findByRole("button", { name: "Follow Office's draft" }));
    await waitFor(() => expect(store.saved.slots).toEqual({ [DRAFT]: 9 }));
    await waitFor(() => expect(last().options.hello).toMatchObject({ slot: 9 }));
    // The button's own read asks nothing about the person.
    expect(readLeague.mock.calls[0]).toEqual([LEAGUE, TOKEN]);
  });
});

describe("it asks as before when the seat is not known", () => {
  const failures: [string, ReadLeague][] = [
    ["Sleeper could not be read", () => Promise.resolve(null)],
    ["the read broke", () => Promise.reject(new Error("offline"))],
    ["the order is not set", () => Promise.resolve(read(null))],
    ["it is another draft", () => Promise.resolve(read(7, "5555"))],
    [
      "the league has drafted",
      () => Promise.resolve({ state: { kind: "drafted" }, name: null, draftSlot: 7 }),
    ],
  ];
  for (const [why, readLeague] of failures) {
    it(`when ${why}`, async () => {
      const { clients, last, store } = show(readLeague, { store: withToken() });
      expect(clients).toHaveLength(1);
      last().feed({ slot: null });
      expect(await screen.findByText("Which team is yours?")).toBeTruthy();
      expect(clients).toHaveLength(1);
      expect(store.saved.slots).toEqual({});
    });
  }

  it("when the answer is slower than the wait, and then takes a late answer", async () => {
    let answer: (value: SleeperLeagueRead | null) => void = () => undefined;
    const readLeague: ReadLeague = () => new Promise((resolve) => (answer = resolve));
    const { last, store } = show(readLeague, { store: withToken() });
    last().feed({ slot: null });
    await screen.findByText("Finding your team…");
    await act(() => {
      vi.advanceTimersByTime(SEAT_WAIT_MS + 10);
      return Promise.resolve();
    });
    expect(await screen.findByText("Which team is yours?")).toBeTruthy();
    await act(() => {
      answer(read(6));
      return Promise.resolve();
    });
    await waitFor(() => expect(store.saved.slots).toEqual({ [DRAFT]: 6 }));
  });

  it("with no league chosen, no username saved, or no way to read leagues", async () => {
    for (const setup of [
      () => show(vi.fn<ReadLeague>(), { store: withToken(), league: false }),
      () => show(undefined, { store: withToken() }),
    ]) {
      const { last } = setup();
      last().feed({ slot: null });
      expect(await screen.findByText("Which team is yours?")).toBeTruthy();
      cleanup();
    }
  });
});

describe("a team the person chose always wins", () => {
  it("keeps the one chosen earlier for this draft, and asks nothing", () => {
    const store = new Store();
    saveRemembered(store, { token: TOKEN, draftId: DRAFT, slots: { [DRAFT]: 3 } });
    const readLeague = vi.fn<ReadLeague>(() => Promise.resolve(read(7)));
    const { last } = show(readLeague, { store });
    expect(last().options.hello).toMatchObject({ slot: 3 });
    expect(readLeague).not.toHaveBeenCalled();
    expect(store.saved.slots).toEqual({ [DRAFT]: 3 });
  });

  it("keeps the one chosen while the lookup runs", async () => {
    let answer: (value: SleeperLeagueRead | null) => void = () => undefined;
    const readLeague: ReadLeague = () => new Promise((resolve) => (answer = resolve));
    const { last, store } = show(readLeague, { store: withToken() });
    last().feed({ slot: null });
    await screen.findByText("Finding your team…");
    await act(() => {
      vi.advanceTimersByTime(SEAT_WAIT_MS + 10);
      return Promise.resolve();
    });
    await screen.findByText("Which team is yours?");
    fireEvent.click(screen.getAllByRole("button", { name: /^4/ })[0] as HTMLElement);
    await waitFor(() => expect(store.saved.slots).toEqual({ [DRAFT]: 4 }));
    await act(() => {
      answer(read(7));
      return Promise.resolve();
    });
    expect(store.saved.slots).toEqual({ [DRAFT]: 4 });
  });

  it("drops a late answer once the person has left the draft", async () => {
    let answer: (value: SleeperLeagueRead | null) => void = () => undefined;
    const readLeague: ReadLeague = () => new Promise((resolve) => (answer = resolve));
    const { last, store } = show(readLeague, { store: withToken() });
    last().feed({ slot: null });
    await screen.findByText("Finding your team…");
    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    await screen.findByRole("button", { name: "Follow the draft" });
    await act(() => {
      answer(read(7));
      return Promise.resolve();
    });
    expect(store.saved.slots).toEqual({});
  });
});

describe("what the lookup leaves alone", () => {
  it("asks nothing for an ESPN draft and never says it is finding the team", async () => {
    const readLeague = vi.fn<ReadLeague>(() => Promise.resolve(read(7)));
    const feed = {
      feedId: `espn-${"e".repeat(32)}`,
      leagueName: "Work",
      teams: 10,
      slot: null,
      picks: 1,
    };
    const readFeeds = () =>
      Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ feeds: [feed] }) });
    const { last } = show(readLeague, { store: withToken(), draft: null, readFeeds });
    fireEvent.click(await screen.findByRole("button", { name: /Work/ }));
    await screen.findByTestId("otc-panel");
    last().feed({ slot: null });
    expect(await screen.findByText("Which team is yours?")).toBeTruthy();
    expect(screen.queryByText("Finding your team…")).toBeNull();
    // The Draft page's own button read of the league may ask; nothing asks for a seat.
    expect(readLeague.mock.calls.filter((call) => call[2] !== undefined)).toEqual([]);
  });
});
