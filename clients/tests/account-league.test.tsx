import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { deviceLeague, useAccountLeague, WAIT_MS } from "../src/league/account-league";
import { forgetAccountProbe } from "../src/site/account-probe";

const THEIRS = { platform: "sleeper", leagueId: "1179000000000000001", username: "Some_Manager" };

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
  forgetAccountProbe();
});

function storage(start: Record<string, string> = {}) {
  const held = new Map(Object.entries(start));
  return {
    getItem: (key: string) => held.get(key) ?? null,
    setItem: (key: string, value: string) => void held.set(key, value),
    removeItem: (key: string) => void held.delete(key),
  };
}

function server(saved: unknown, signedIn = true) {
  vi.spyOn(window, "fetch").mockImplementation(() =>
    Promise.resolve(new Response(JSON.stringify({ google: true, signedIn }))),
  );
  const calls: { method: string; body: unknown }[] = [];
  const fetch = vi.fn((_url: string, init: { method?: string; body?: string }) => {
    calls.push({ method: init.method ?? "GET", body: JSON.parse(init.body ?? "null") });
    return Promise.resolve({ status: 200, json: () => Promise.resolve(saved) });
  });
  return { fetch, calls };
}

function page(
  api: ReturnType<typeof server>,
  store = storage(),
  token = "",
  taken: () => void = vi.fn(),
) {
  let picked = (): void => undefined;
  function Page() {
    const account = useAccountLeague(
      { storage: store, fetch: api.fetch, serverUrl: "https://s" },
      token,
      taken,
    );
    picked = account.picked;
    return <p>{account.waiting ? "waiting" : "ready"}</p>;
  }
  render(<Page />);
  return { store, taken, pick: () => picked() };
}

const ready = () => screen.findByText("ready");

describe("a device with no league", () => {
  it.each([THEIRS, { platform: "espn", leagueId: "24681357", username: null }])(
    "takes the account's $platform league before asking for one",
    async (saved) => {
      const api = server(saved);
      const { store, taken } = page(api);
      expect(await screen.findByText("waiting")).toBeTruthy();
      await ready();
      expect(deviceLeague(store)).toEqual(saved);
      expect(taken).toHaveBeenCalledTimes(1);
      expect(api.calls.map((c) => c.method)).toEqual(["GET"]);
    },
  );

  it.each([
    { platform: null, leagueId: null, username: null },
    { ...THEIRS, username: "<script>" },
    { ...THEIRS, leagueId: "12; x" },
    "nonsense",
  ])("asks for the league when the account's answer is %j", async (saved) => {
    const api = server(saved);
    const { store, taken } = page(api);
    await waitFor(() => expect(api.calls).toHaveLength(1));
    await ready();
    expect(deviceLeague(store)).toBeNull();
    expect(taken).not.toHaveBeenCalled();
  });

  it("asks nothing of the account when signed out", async () => {
    const api = server(THEIRS, false);
    page(api);
    await waitFor(() => expect(window.fetch).toHaveBeenCalled());
    await ready();
    expect(api.calls).toEqual([]);
  });

  it("does not wait, or ask, with an access key", () => {
    const api = server(THEIRS);
    page(api, storage(), "otc_made_up");
    expect(screen.getByText("ready")).toBeTruthy();
    expect(api.calls).toEqual([]);
  });

  it("stops waiting after two seconds, and a late answer changes nothing", async () => {
    vi.useFakeTimers();
    let answer: (value: unknown) => void = () => undefined;
    const api = server(THEIRS);
    api.fetch.mockImplementation(() =>
      Promise.resolve({ status: 200, json: () => new Promise((done) => (answer = done)) }),
    );
    const { store, taken } = page(api);
    await vi.advanceTimersByTimeAsync(WAIT_MS);
    expect(screen.getByText("ready")).toBeTruthy();
    answer(THEIRS);
    await vi.advanceTimersByTimeAsync(10);
    expect(deviceLeague(store)).toBeNull();
    expect(taken).not.toHaveBeenCalled();
  });
});

describe("a device with a league", () => {
  const mine = { "ontheclock.league.espn.v1": "24681357", "ontheclock.league.platform.v1": "espn" };

  it("keeps its own, and writes nothing over the account's", async () => {
    const api = server(THEIRS);
    const { store } = page(api, storage(mine));
    expect(screen.getByText("ready")).toBeTruthy();
    await waitFor(() => expect(api.calls).toHaveLength(1));
    expect(deviceLeague(store)?.leagueId).toBe("24681357");
    expect(api.calls.map((c) => c.method)).toEqual(["GET"]);
  });

  it("gives it to an account that has none", async () => {
    const api = server({ platform: null, leagueId: null, username: null });
    page(api, storage(mine));
    await waitFor(() =>
      expect(api.calls.at(-1)).toEqual({
        method: "PUT",
        body: { platform: "espn", leagueId: "24681357", username: null },
      }),
    );
  });

  it("does not count a site with no league chosen there as a pick", async () => {
    vi.useFakeTimers();
    const api = server(THEIRS);
    const { store, pick } = page(api);
    store.setItem("ontheclock.league.platform.v1", "espn");
    pick(); // before the account's answer is read
    await vi.advanceTimersByTimeAsync(10);
    expect(deviceLeague(store)).toEqual(THEIRS);
    expect(api.calls.map((c) => c.method)).toEqual(["GET"]);
  });

  it("sends what is picked here", async () => {
    const api = server(THEIRS);
    const { store, pick } = page(api, storage(mine));
    store.setItem("ontheclock.league.espn.v1", "99");
    pick();
    await waitFor(() =>
      expect(
        api.calls.some((c) => c.method === "PUT" && JSON.stringify(c.body).includes("99")),
      ).toBe(true),
    );
  });
});
