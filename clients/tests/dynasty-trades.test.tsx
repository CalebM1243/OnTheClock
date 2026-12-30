import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DynastyTradeOut, DynastyTradeValues } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { carriedSides, carryHref, keepNames } from "../src/core/trade-carry";
import { DynastyApp } from "../src/dynasty/DynastyApp";
import { googleStartHref } from "../src/site/account-probe";
import {
  CHECK_PATH,
  checkTrade,
  type DynastyFetch,
  failure,
  loadValues,
  looksLikeTrade,
  looksLikeValues,
  VALUES_PATH,
} from "../src/dynasty/load";
import { detail, headline, matching, pickLabel, pickValue } from "../src/dynasty/TradeBuilder";
import { filterPlayers } from "../src/dynasty/ValueTables";
import { LEAGUE_KEY, LEAGUE_WAIT_MS } from "../src/dynasty/league-format";
import { rememberSleeper } from "../src/site/league-link";
import {
  DEFAULT_SETUP,
  SETUP_KEY,
  saveSetup,
  withSlots,
  type Lineup,
} from "../src/site/league-setup";
import { NEEDS_HTTPS } from "../src/stats/load";

afterEach(() => {
  cleanup();
  history.replaceState(null, "", location.pathname);
});

const TOKEN = "dynasty-token-0123456789";
const POSITIONS = ["QB", "RB", "WR", "TE"];

function values(format: "1qb" | "sf" = "1qb"): DynastyTradeValues {
  const names = ["Bijan Robinson", "Ja'Marr Chase", "Josh Allen", "Brock Bowers", "Puka Nacua"];
  const players = Array.from({ length: 60 }, (_, i) => ({
    playerId: `p${i}`,
    name: names[i] ?? `Player ${i}`,
    position: POSITIONS[i % 4] ?? "WR",
    team: i % 7 === 0 ? null : "KC",
    place: i + 1,
    value: Math.round(300 * Math.exp(-(i + 1) / 47) * 10) / 10,
  }));
  const picks = [1, 2, 3, 4].flatMap((round) =>
    [null, ...Array.from({ length: 12 }, (_, i) => i + 1)].map((slot) => ({
      round,
      slot,
      value: Math.round((200 / round) * (slot === null ? 0.5 : 1 / slot)),
    })),
  );
  return {
    format,
    season: "2027",
    horizon: 3,
    teams: 12,
    fittedOn: "ppr startups 2021-2024",
    players,
    picks,
    margins: [{ lead: 0.1, trades: 100, right: 0.77 }],
    evenLead: 0.1,
  };
}

const TRADE: DynastyTradeOut = {
  format: "1qb",
  sides: [
    { items: [{ label: "Bijan Robinson", value: 294, playerId: "p0" }], total: 294 },
    { items: [{ label: "2027 pick 1.03", value: 66, playerId: null }], total: 66 },
  ],
  favored: 0,
  lead: 0.776,
  rightShare: 0.85,
  unknown: [],
};

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

interface Call {
  url: string;
  method: string | undefined;
  auth: string | undefined;
  body: unknown;
}

/** A server that wants `TOKEN`, or no key at all when `open`. */
function server(open = false, trade: DynastyTradeOut = TRADE) {
  const calls: Call[] = [];
  const fetch: DynastyFetch = (url, init) => {
    const auth = init.headers.Authorization;
    const body = init.body === undefined ? undefined : (JSON.parse(init.body) as unknown);
    calls.push({ url, method: init.method, auth, body });
    if (!open && auth !== `Bearer ${TOKEN}`) return Promise.resolve(answer(401));
    if (url.includes(CHECK_PATH)) return Promise.resolve(answer(200, trade));
    const format = url.endsWith("format=sf") ? "sf" : "1qb";
    return Promise.resolve(answer(200, values(format)));
  };
  return { calls, fetch };
}

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

describe("loading the chart and checking a trade", () => {
  it("sends the key and reads the values", async () => {
    const { calls, fetch } = server();
    const loaded = await loadValues(fetch, "https://x.test", TOKEN, "sf");
    expect(loaded.kind).toBe("ok");
    expect(calls[0]).toMatchObject({
      url: `https://x.test${VALUES_PATH}?format=sf`,
      method: "GET",
      auth: `Bearer ${TOKEN}`,
      body: undefined,
    });
  });

  it("posts both sides of a trade", async () => {
    const { calls, fetch } = server();
    const checked = await checkTrade(fetch, "https://x.test", TOKEN, "1qb", [
      { players: ["p0"], picks: [] },
      { players: [], picks: [{ season: 2027, round: 1, slot: null }] },
    ]);
    expect(checked).toEqual({ kind: "ok", trade: TRADE });
    expect(calls[0]?.method).toBe("POST");
    expect(calls[0]?.body).toEqual({
      format: "1qb",
      sides: [
        { players: ["p0"], picks: [] },
        { players: [], picks: [{ season: 2027, round: 1, slot: null }] },
      ],
    });
  });

  it("never sends the key over plain http to another computer", async () => {
    const { calls, fetch } = server();
    const loaded = await loadValues(fetch, "http://ontheclock.example", TOKEN, "1qb");
    expect(calls[0]?.auth).toBeUndefined();
    expect(loaded).toEqual({ kind: "problem", message: NEEDS_HTTPS });
  });

  it.each([
    [401, "", { kind: "needs-key", wrongKey: false }],
    [401, TOKEN, { kind: "needs-key", wrongKey: true }],
  ])("asks for a key on %i", (status, token, expected) => {
    expect(failure(status, token)).toEqual(expected);
  });

  it.each([
    [422, "couldn't read"],
    [429, "Wait a minute"],
    [503, "can't be read right now"],
    [500, "(500)"],
  ])("explains a %i", async (status, words) => {
    const loaded = await loadValues(
      () => Promise.resolve(answer(status, { detail: "x" })),
      "https://x.test",
      "",
      "1qb",
    );
    expect(loaded.kind === "problem" && loaded.message).toContain(words);
  });

  it("refuses answers of the wrong shape and never throws", async () => {
    const odd = await loadValues(
      () => Promise.resolve(answer(200, "<html>")),
      "https://x.test",
      "",
      "1qb",
    );
    expect(odd.kind).toBe("problem");
    const down = await checkTrade(
      () => Promise.reject(new Error("down")),
      "https://x.test",
      "",
      "1qb",
      [
        { players: [], picks: [] },
        { players: [], picks: [] },
      ],
    );
    expect(down.kind).toBe("problem");
    expect(looksLikeValues(null)).toBe(false);
    expect(looksLikeTrade({ sides: [] })).toBe(false);
    expect(looksLikeTrade(TRADE)).toBe(true);
  });

  it("gives up after its timeout", async () => {
    vi.useFakeTimers();
    try {
      const fetch: DynastyFetch = (_url, init) =>
        new Promise((_resolve, reject) => {
          init.signal?.addEventListener("abort", () => reject(new Error("aborted")));
        });
      const pending = loadValues(fetch, "https://x.test", "", "1qb", 50);
      await vi.advanceTimersByTimeAsync(60);
      expect((await pending).kind).toBe("problem");
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("the page's pieces", () => {
  it("finds players by every word typed, leaving out the ones already taken", () => {
    const players = values().players;
    expect(matching(players, "", new Set())).toEqual([]);
    expect(matching(players, "jos al", new Set()).map((p) => p.name)).toEqual(["Josh Allen"]);
    expect(matching(players, "josh", new Set(["p2"]))).toEqual([]);
    expect(matching(players, "player", new Set())).toHaveLength(6);
  });

  it("filters the table by name and position", () => {
    const players = values().players;
    expect(filterPlayers(players, "", "All")).toHaveLength(60);
    expect(filterPlayers(players, "", "QB").every((p) => p.position === "QB")).toBe(true);
    expect(filterPlayers(players, "bowers", "TE").map((p) => p.name)).toEqual(["Brock Bowers"]);
    expect(filterPlayers(players, "bowers", "QB")).toEqual([]);
  });

  it("labels and values picks", () => {
    expect(pickLabel({ season: 2027, round: 1, slot: 3 })).toBe("2027 pick 1.03");
    expect(pickLabel({ season: 2028, round: 2, slot: null })).toBe("2028 round 2 pick");
    expect(pickValue(values(), { season: 2027, round: 2, slot: 1 })).toBe(100);
    expect(pickValue(values(), { season: 2027, round: 2, slot: null })).toBe(50);
  });

  it("says who gets more, and how sure the chart is", () => {
    expect(headline(TRADE)).toBe("You give more, by 78%. You give 294, you get 66.");
    expect(headline({ ...TRADE, favored: 1 })).toContain("You get more");
    expect(headline({ ...TRADE, favored: null, lead: 0.05 })).toContain("About even");
    expect(detail(TRADE)).toContain("85% of made-up trades");
    expect(detail({ ...TRADE, favored: null, rightShare: null })).toContain("coin flip");
    expect(detail({ ...TRADE, unknown: ["x"] })).toContain(
      "1 player(s) aren't on the dynasty list",
    );
  });

  it("says superflex managers pay less for later years' picks, and only then", () => {
    const today = "Picks are valued without a discount for being a year or two away.";
    const later =
      "Later years' picks aren't marked down here. Superflex managers usually pay about a " +
      "sixth less for them.";
    const superflex: DynastyTradeOut = { ...TRADE, format: "sf" };
    expect(detail(superflex, true)).toContain(later);
    expect(detail(superflex, true)).not.toContain(today);
    for (const other of [detail(superflex, false), detail(TRADE, true), detail(TRADE, false)]) {
      expect(other).toContain(today);
      expect(other).not.toContain("Superflex managers");
    }
  });
});

function app(open = true, fetch = server(open).fetch, storage: TextStore = new Store()) {
  return render(
    <DynastyApp serverUrl="https://x.test" storage={storage} fetch={fetch} thisYear={2027} />,
  );
}

const search = (side: string) =>
  within(screen.getByRole("region", { name: side })).getByPlaceholderText("Name");
const add = (kind: "player" | "pick", side: string): void => {
  fireEvent.click(screen.getByRole("button", { name: `Add a ${kind}: ${side}` }));
};

describe("DynastyApp", () => {
  it("shows the chart, builds a trade and checks it", async () => {
    const { calls, fetch } = server(true);
    app(true, fetch);
    await screen.findByRole("table", { name: "Player values" });
    expect(screen.getAllByText("Bijan Robinson").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "Check a trade" }));
    add("player", "You give");
    fireEvent.input(search("You give"), { target: { value: "bijan" } });
    fireEvent.click(await screen.findByRole("button", { name: /Bijan Robinson/ }));
    add("player", "You get");
    fireEvent.input(search("You get"), { target: { value: "chase" } });
    fireEvent.click(await screen.findByRole("button", { name: /Ja'Marr Chase/ }));
    add("pick", "You get");
    fireEvent.click(screen.getByRole("button", { name: "Add pick" }));
    expect(screen.getByText("2027 round 1 pick")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Check the trade" }));
    await screen.findByText(/You give more, by 78%/);
    const posted = calls.find((c) => c.method === "POST");
    expect(posted?.body).toEqual({
      format: "1qb",
      sides: [
        { players: ["p0"], picks: [] },
        { players: ["p1"], picks: [{ season: 2027, round: 1, slot: null }] },
      ],
    });

    fireEvent.click(screen.getByRole("button", { name: "Remove Bijan Robinson" }));
    expect(screen.queryByText(/You give more/)).toBeNull(); // a changed trade drops the old verdict
  });

  it("drops the answer about a trade that was changed while it was being checked", async () => {
    const at = server(true);
    let reply = (): void => undefined;
    const fetch: DynastyFetch = async (url, init) => {
      if (url.includes(CHECK_PATH)) await new Promise<void>((done) => (reply = done));
      return at.fetch(url, init);
    };
    app(true, fetch);
    await screen.findByRole("table", { name: "Player values" });
    fireEvent.click(screen.getByRole("button", { name: "Check a trade" }));
    for (const name of ["Bijan Robinson", "Josh Allen"]) {
      if (name === "Bijan Robinson") add("player", "You give");
      fireEvent.input(search("You give"), { target: { value: name } });
      fireEvent.click(await screen.findByRole("button", { name: new RegExp(`^${name}`) }));
    }
    fireEvent.click(screen.getByRole("button", { name: "Check the trade" }));
    fireEvent.click(await screen.findByRole("button", { name: "Remove Bijan Robinson" }));
    reply();
    const again = await screen.findByRole("button", { name: "Check the trade" });
    expect(screen.queryByText(/You give more/)).toBeNull();
    fireEvent.click(again);
    await waitFor(() => expect(screen.getByRole("button", { name: "Checking…" })).toBeTruthy());
    reply();
    await screen.findByText(/You give more/);
  });

  it("reloads for superflex", async () => {
    const { calls, fetch } = server(true);
    app(true, fetch);
    await screen.findByRole("table", { name: "Player values" });
    fireEvent.click(screen.getByRole("button", { name: "Superflex" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("format=sf"))).toBe(true));
    expect(screen.getByRole("button", { name: "Superflex" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
  });

  it.each([
    ["2028", true],
    ["2027", false],
  ])("knows whether a superflex trade's %s pick is a later year's", async (season, later) => {
    const { calls, fetch } = server(true, { ...TRADE, format: "sf" });
    app(true, fetch);
    await screen.findByRole("table", { name: "Player values" });
    fireEvent.click(screen.getByRole("button", { name: "Superflex" }));
    // The new format's values start the trade over, so wait until they are in.
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("format=sf"))).toBe(true));
    await act(() => new Promise((done) => setTimeout(done, 0)));
    fireEvent.click(screen.getByRole("button", { name: "Check a trade" }));
    add("pick", "You get");
    fireEvent.change(screen.getByLabelText("Season"), { target: { value: season } });
    fireEvent.click(screen.getByRole("button", { name: "Add pick" }));
    fireEvent.click(screen.getByRole("button", { name: "Check the trade" }));
    await screen.findByText(/You give more/);
    expect(screen.queryByText(/usually pay about a sixth less/) !== null).toBe(later);
  });

  it("opens the values first and keeps the view in the address", async () => {
    app();
    await screen.findByRole("table", { name: "Player values" });
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Dynasty values");
    expect(screen.getByText("Points above a starter, next 3 seasons.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Picks" }));
    expect(location.hash).toBe("#picks");
    fireEvent.click(screen.getByRole("button", { name: "Check a trade" }));
    expect(location.hash).toBe("#trade");
    fireEvent.click(screen.getByRole("button", { name: "Player values" }));
    expect(location.hash).toBe("");
  });

  it("shows 50 players, then more", async () => {
    app();
    const table = await screen.findByRole("table", { name: "Player values" });
    expect(table.querySelectorAll("tbody tr")).toHaveLength(50);
    fireEvent.click(screen.getByRole("button", { name: "Show more" }));
    const rows = table.querySelectorAll("tbody tr");
    expect(rows).toHaveLength(60);
    expect(document.activeElement).toBe(rows[50]);
  });

  it("says a trade was cleared when the format changes under it", async () => {
    app();
    await screen.findByRole("table", { name: "Player values" });
    fireEvent.click(screen.getByRole("button", { name: "Check a trade" }));
    add("pick", "You give");
    fireEvent.click(screen.getByRole("button", { name: "Add pick" }));
    fireEvent.click(screen.getByRole("button", { name: "Superflex" }));
    expect(await screen.findByText(/Your trade was cleared/)).toBeTruthy();
  });

  it("asks for the key, keeps it, and loads with it", async () => {
    const storage = new Store();
    const { fetch } = server(false);
    app(false, fetch, storage);
    const input = await screen.findByLabelText("Access key");
    fireEvent.input(input, { target: { value: TOKEN } });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    await screen.findByRole("table", { name: "Player values" });
    expect([...storage.data.values()].join("")).toContain(TOKEN);
  });

  it("offers a retry when the server can't answer", async () => {
    let fail = true;
    const good = server(true).fetch;
    const fetch: DynastyFetch = (url, init) =>
      fail ? Promise.resolve(answer(503, { detail: "x" })) : good(url, init);
    app(true, fetch);
    await screen.findByText(/can't be read right now/);
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByRole("table", { name: "Player values" });
  });
});

describe("the league's own quarterback setting", () => {
  const LEAGUE = { leagueId: "119000000000000001", username: "gravyboat", name: "Lakeside League" };
  const pressed = (name: string) =>
    screen.getByRole("button", { name }).getAttribute("aria-pressed");
  const table = () => screen.findByRole("table", { name: "Player values" });

  function saved(lineup: Lineup): Store {
    const storage = new Store();
    saveSetup(storage, {
      ...DEFAULT_SETUP,
      source: { kind: "sleeper", id: LEAGUE.leagueId, name: LEAGUE.name },
      slots: withSlots(DEFAULT_SETUP.slots, { lineup }),
    });
    return storage;
  }

  /** `server` that also answers the read of a named Sleeper league with `lineup`. */
  function withLeague(lineup: Lineup | "never" | "fails", open = true) {
    const { calls, fetch: rest } = server(open);
    const fetch: DynastyFetch = (url, init) => {
      if (!url.includes("/keepers/sleeper/")) return rest(url, init);
      calls.push({ url, method: init.method, auth: init.headers.Authorization, body: null });
      if (!open && init.headers.Authorization !== `Bearer ${TOKEN}`)
        return Promise.resolve(answer(401));
      if (lineup === "never") return new Promise(() => undefined);
      if (lineup === "fails") return Promise.resolve(answer(503));
      const league = { lineup, flex: 1, bench: 6, kicker: false, slots: {}, passTd: 4 };
      return Promise.resolve(answer(200, { league, players: [] }));
    };
    const values = () => calls.filter((c) => c.url.includes(VALUES_PATH)).map((c) => c.url);
    return { calls, fetch, values };
  }

  it.each(["sf", "2qb"] as const)("opens on superflex for a saved %s league", async (lineup) => {
    const { calls, fetch } = server(true);
    app(true, fetch, saved(lineup));
    await table();
    expect(calls).toHaveLength(1);
    expect(calls[0]?.url).toMatch(/format=sf$/);
    expect(pressed("Superflex")).toBe("true");
    expect(screen.getByText(/Superflex values, for Lakeside League\.$/)).toBeTruthy();
  });

  it("opens as before for a saved 1 QB league", async () => {
    const { calls, fetch } = server(true);
    app(true, fetch, saved("1qb"));
    await table();
    expect(calls.map((c) => c.url.split("=")[1])).toEqual(["1qb"]);
    expect(screen.getByText("Points above a starter, next 3 seasons.")).toBeTruthy();
  });

  it("reads the record the prep pages save, and a damaged one is no league", async () => {
    expect(LEAGUE_KEY).toBe(SETUP_KEY);
    const storage = new Store();
    storage.setItem(LEAGUE_KEY, '{"slots":');
    const { calls, fetch } = server(true);
    app(true, fetch, storage);
    await table();
    expect(calls.map((c) => c.url.split("=")[1])).toEqual(["1qb"]);
  });

  it("opens as before when storage can't be read", async () => {
    const { calls, fetch } = server(true);
    const blocked: TextStore = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    };
    app(true, fetch, blocked);
    await table();
    expect(calls.map((c) => c.url.split("=")[1])).toEqual(["1qb"]);
  });

  it("keeps a choice made here, stops naming the league, and clears a trade", async () => {
    const { calls, fetch } = server(true);
    app(true, fetch, saved("sf"));
    await table();
    fireEvent.click(screen.getByRole("button", { name: "Check a trade" }));
    add("pick", "You give");
    fireEvent.click(screen.getByRole("button", { name: "Add pick" }));
    fireEvent.click(screen.getByRole("button", { name: "1 QB" }));
    expect(await screen.findByText(/Your trade was cleared/)).toBeTruthy();
    await waitFor(() => expect(calls.at(-1)?.url).toMatch(/format=1qb$/));
    expect(pressed("1 QB")).toBe("true");
    expect(screen.queryByText(/Lakeside League/)).toBeNull();
  });

  it("reads a league only named on the League page before asking for values", async () => {
    const storage = new Store();
    rememberSleeper(storage, LEAGUE);
    const before = new Map(storage.data);
    const { fetch, values } = withLeague("sf");
    app(true, fetch, storage);
    await table();
    expect(values()).toHaveLength(1);
    expect(values()[0]).toMatch(/format=sf$/);
    expect(screen.getByText(/for Lakeside League\.$/)).toBeTruthy();
    expect(storage.data).toEqual(before);
  });

  it("never takes the last league's lineup for the one named now", async () => {
    const storage = saved("sf");
    rememberSleeper(storage, { ...LEAGUE, leagueId: "119000000000000002", name: "Other" });
    const { fetch, values } = withLeague("fails");
    app(true, fetch, storage);
    await table();
    expect(values()).toHaveLength(1);
    expect(values()[0]).toMatch(/format=1qb$/);
  });

  it("reads the league once signed in", async () => {
    const storage = new Store();
    rememberSleeper(storage, LEAGUE);
    const { fetch, values } = withLeague("sf", false);
    app(false, fetch, storage);
    fireEvent.input(await screen.findByLabelText("Access key"), { target: { value: TOKEN } });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    await table();
    expect(values().at(-1)).toMatch(/format=sf$/);
  });

  it("stops waiting for a slow league", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const storage = new Store();
      rememberSleeper(storage, LEAGUE);
      const { fetch, values } = withLeague("never");
      app(true, fetch, storage);
      expect(values()).toEqual([]);
      await vi.advanceTimersByTimeAsync(LEAGUE_WAIT_MS);
      await table();
      expect(values()[0]).toMatch(/format=1qb$/);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("a trade brought from this season's check (#3200)", () => {
  afterEach(() => sessionStorage.clear());

  /** Sleeper's ids are numbers: the made-up list's players, numbered from 1. */
  const numbered =
    (fetch: DynastyFetch): DynastyFetch =>
    (url, init) => {
      if (!url.includes(VALUES_PATH)) return fetch(url, init);
      const list = values(url.endsWith("format=sf") ? "sf" : "1qb");
      const players = list.players.map((p, at) => ({ ...p, playerId: String(at + 1) }));
      return Promise.resolve(answer(200, { ...list, players }));
    };

  function open(search: string, store = new Store()) {
    history.replaceState(null, "", `${location.pathname}${search}`);
    const { calls, fetch } = server(true);
    render(
      <DynastyApp
        serverUrl="https://x.test"
        storage={store}
        fetch={numbered(fetch)}
        thisYear={2027}
      />,
    );
    return calls;
  }
  const checks = (calls: Call[]) => calls.filter((c) => c.url.includes(CHECK_PATH));
  const back = () => screen.queryByRole("link", { name: "Back to this season's check" });

  it("fills both sides and checks once by itself, on the check's own view", async () => {
    const calls = open("?give=1.2&get=3");
    await screen.findByText(/^You give more|^You get more|^About even/);
    expect(checks(calls)).toHaveLength(1);
    expect((checks(calls)[0]!.body as { sides: unknown }).sides).toEqual([
      { players: ["1", "2"], picks: [] },
      { players: ["3"], picks: [] },
    ]);
    expect(back()?.getAttribute("href")).toBe("/app/league/#trade");
  });

  it("names a player the values lack, leaves him out and waits", async () => {
    keepNames(
      () => sessionStorage,
      [
        { playerId: "1", name: "Josh Allen" },
        { playerId: "99999", name: "Jo Li" },
      ],
    );
    const calls = open("?give=1.99999&get=3.88888");
    expect(await screen.findByText("No value for Jo Li and 1 player.")).toBeTruthy();
    expect(checks(calls)).toHaveLength(0);
    expect(back()).toBeTruthy();
  });

  it("starts over when the format is picked by hand", async () => {
    const calls = open("?give=1&get=3");
    await screen.findByText(/^You give more|^You get more|^About even/);
    fireEvent.click(screen.getByRole("button", { name: "Superflex" }));
    await screen.findByText(/Your trade was cleared/);
    await waitFor(() => expect(back()).toBeNull());
    expect(checks(calls)).toHaveLength(1);
  });

  it("opens on the values, with no way back, when the address names nobody", async () => {
    open("?give=abc");
    await screen.findByRole("heading", { name: "Value by place on the list" });
    expect(screen.getByRole("button", { name: "Player values", pressed: true })).toBeTruthy();
    expect(back()).toBeNull();
  });

  it("marks your own players in a Sleeper dynasty league", async () => {
    const store = new Store();
    rememberSleeper(store, { leagueId: "123456789", username: "me_user", name: "Forever" });
    history.replaceState(null, "", location.pathname);
    const { fetch } = server(true);
    const roster: DynastyFetch = (url, init) =>
      url.includes("/dynasty-roster")
        ? Promise.resolve(answer(200, { players: [{ playerId: "3" }] }))
        : numbered(fetch)(url, init);
    render(
      <DynastyApp serverUrl="https://x.test" storage={store} fetch={roster} thisYear={2027} />,
    );
    const marks = await screen.findAllByText("Yours");
    expect(marks).toHaveLength(1);
    expect(marks[0]!.closest("tr")?.textContent).toContain("Josh Allen");
  });
});

describe("the address of a carried trade (#3200)", () => {
  it("takes digits only, twelve a side, and no player twice", () => {
    expect(carriedSides("?give=1.2&get=3")).toEqual({ give: ["1", "2"], get: ["3"] });
    expect(carriedSides("?give=1,2,abc,<b>,2&get=1,3")).toEqual({ give: ["1", "2"], get: ["3"] });
    const many = Array.from({ length: 20 }, (_, i) => i + 1).join(".");
    expect(carriedSides(`?give=${many}`)?.give).toHaveLength(12);
    expect(carriedSides("?give=abc&get=")).toBeNull();
    expect(carriedSides("")).toBeNull();
  });

  it("builds a link that a sign-in with Google brings back whole", () => {
    const who = (playerId: string) => ({ playerId, name: playerId });
    const href = carryHref([who("1"), who("2")], [who("3"), who("KC")]);
    expect(href).toBe("/app/dynasty/?give=1.2&get=3#trade");
    expect(googleStartHref(href.replace("#trade", ""))).toContain(
      encodeURIComponent("/app/dynasty/?give=1.2&get=3"),
    );
    expect(carryHref([], [])).toBe("/app/dynasty/#trade");
  });
});
