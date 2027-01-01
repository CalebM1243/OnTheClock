/** Issue #1008: opening an alert's link asks for each thing once. */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { pageLinks } from "../src/league/deep-link";
import { LeagueApp } from "../src/league/LeagueApp";
import { ESPN_CHOICE_KEY, loadEspnLeagues, type LeagueFetch } from "../src/league/load";
import { browserTabHistory } from "../src/league/tab-history";
import { leagueCode } from "./league-code";

beforeAll(leagueCode);

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const SLEEPER = "1180208371531350016";
const ESPN = "123456";
const OTHER = "654321";

class Store implements TextStore {
  readonly data = new Map<string, string>([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN })],
  ]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function fakePage(hash: string) {
  const location = { hash, href: "https://s/app/league/", pathname: "/app/league/", search: "" };
  let state: unknown = null;
  const page = {
    location,
    history: {
      get state() {
        return state;
      },
      pushState(next: unknown) {
        state = next;
      },
      replaceState(next: unknown, _unused: string, url?: string | null) {
        state = next;
        if (typeof url === "string") location.hash = "";
      },
    },
    addEventListener() {},
    removeEventListener() {},
  };
  return page;
}

const reply = (status: number, body: unknown = {}) => ({
  status,
  json: () => Promise.resolve(body),
});

function server(leagues: readonly string[] = [ESPN]) {
  const urls: string[] = [];
  const fetch: LeagueFetch = (url) => {
    urls.push(url.replace("https://x.test", ""));
    if (url.endsWith("/api/v1/espn/leagues")) {
      return Promise.resolve(
        reply(
          200,
          leagues.map((leagueId) => ({ leagueId, season: 2026, readAt: "2026-12-20T00:00:00Z" })),
        ),
      );
    }
    return Promise.resolve(reply(404));
  };
  const count = (part: string): number => urls.filter((u) => u.includes(part)).length;
  const list = (): number => urls.filter((u) => u === "/api/v1/espn/leagues").length;
  return { urls, fetch, count, list };
}

function open(store: Store, fetch: LeagueFetch, hash: string) {
  return open2(store, fetch, hash, fakePage(hash));
}

function open2(store: Store, fetch: LeagueFetch, hash: string, page: ReturnType<typeof fakePage>) {
  render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={store}
      fetch={fetch}
      now={() => 0}
      links={pageLinks(page, undefined)}
      startHash={hash}
      tabHistory={browserTabHistory(page)}
    />,
  );
  return page;
}

const settle = () => new Promise((r) => setTimeout(r, 60));

describe("an alert's link", () => {
  it("Sleeper: starts at the linked league and reads its lineup once", async () => {
    const { count, fetch } = server();
    const store = new Store();
    store.data.set(
      "ontheclock.league.v1",
      JSON.stringify({ leagueId: "999", username: "someone_else" }),
    );
    const page = open(store, fetch, `#lineup/sleeper/${SLEEPER}/me`);
    await waitFor(() => expect(count(`/leagues/${SLEEPER}/lineup`)).toBe(1));
    await settle();
    expect(count(`/leagues/${SLEEPER}/lineup`)).toBe(1);
    expect(count("/leagues/999/")).toBe(0); // the league used last is never read
    expect(page.location.hash).toBe(""); // taken out of the address
    expect(screen.getByRole("button", { name: "Lineup" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
  });

  it("ESPN: reads the list once and the lineup once, beside it", async () => {
    const { count, fetch, urls, list } = server();
    const store = new Store();
    open(store, fetch, `#lineup/espn/${ESPN}`);
    await waitFor(() => expect(count(`/leagues/${ESPN}/lineup`)).toBe(1));
    await settle();
    expect(list()).toBe(1);
    expect(count(`/leagues/${ESPN}/lineup`)).toBe(1);
    // The lineup is asked for without waiting for the list.
    expect(urls.findIndex((u) => u.includes("/lineup"))).toBeLessThan(
      urls.findIndex((u) => u.endsWith("/api/v1/espn/leagues")) + 2,
    );
  });

  it("ESPN, plain visit: the bar and the tab share one read of the list", async () => {
    const { count, fetch, list } = server();
    const store = new Store();
    store.data.set("ontheclock.league.platform.v1", "espn");
    store.data.set(ESPN_CHOICE_KEY, ESPN);
    open(store, fetch, "");
    await settle();
    expect(list()).toBe(1);
    expect(count(`/leagues/${ESPN}/lineup`)).toBe(1);
  });

  it("ESPN: a chosen league the list lacks gives way to the first one listed", async () => {
    const { count, fetch } = server([OTHER]);
    const store = new Store();
    open(store, fetch, `#lineup/espn/${ESPN}`);
    await waitFor(() => expect(count(`/leagues/${OTHER}/lineup`)).toBe(1));
  });
});

describe("loadEspnLeagues", () => {
  it("shares a read in flight, and reads again once it is done", async () => {
    const { fetch, list } = server();
    const [a, b] = await Promise.all([
      loadEspnLeagues(fetch, "https://x.test", TOKEN),
      loadEspnLeagues(fetch, "https://x.test", TOKEN),
    ]);
    expect(a).toBe(b);
    expect(list()).toBe(1);
    await loadEspnLeagues(fetch, "https://x.test", TOKEN);
    expect(list()).toBe(2);
  });

  it("keeps one read per person and per time limit", async () => {
    const { fetch, list } = server();
    await Promise.all([
      loadEspnLeagues(fetch, "https://x.test", TOKEN),
      loadEspnLeagues(fetch, "https://x.test", "another-token-0123456789"),
      loadEspnLeagues(fetch, "https://x.test", TOKEN, 3000),
      loadEspnLeagues(fetch, "https://x.test", TOKEN, 3000),
    ]);
    expect(list()).toBe(3);
  });
});

describe("the first draw", () => {
  it("ESPN: asks for the chosen league's lineup before the list has answered", async () => {
    const urls: string[] = [];
    let release!: () => void;
    const held = new Promise<void>((r) => (release = r));
    const fetch: LeagueFetch = async (url) => {
      urls.push(url.replace("https://x.test", ""));
      if (url.endsWith("/api/v1/espn/leagues")) {
        await held;
        return reply(200, [{ leagueId: ESPN, season: 2026, readAt: "2026-12-20T00:00:00Z" }]);
      }
      return reply(404);
    };
    const store = new Store();
    store.data.set("ontheclock.league.platform.v1", "espn");
    store.data.set(ESPN_CHOICE_KEY, ESPN);
    open(store, fetch, "");
    await waitFor(() => expect(urls.some((u) => u.includes(`/leagues/${ESPN}/lineup`))).toBe(true));
    expect(urls).toContain("/api/v1/espn/leagues");
    release();
  });

  it("starts on the linked tab, before the address watcher runs", () => {
    const { fetch } = server();
    const page = fakePage(`#waivers/sleeper/${SLEEPER}/me`);
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={new Store()}
        fetch={fetch}
        now={() => 0}
        startHash={`#waivers/sleeper/${SLEEPER}/me`}
        tabHistory={browserTabHistory(page)}
      />,
    );
    expect(screen.getByRole("button", { name: "Waivers" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
  });

  it.each(["waivers", "lineup"])(
    "the home-screen menu's #%s, with no league, opens the league used last",
    async (tab) => {
      const { count, fetch } = server();
      const store = new Store();
      store.data.set("ontheclock.league.v1", JSON.stringify({ leagueId: SLEEPER, username: "me" }));
      const page = open(store, fetch, `#${tab}`);
      await waitFor(() => expect(count(`/leagues/${SLEEPER}/${tab}`)).toBeGreaterThan(0));
      expect(page.location.hash).toBe("");
      const name = tab === "lineup" ? "Lineup" : "Waivers";
      expect(screen.getByRole("button", { name }).getAttribute("aria-pressed")).toBe("true");
    },
  );

  it("the same link tapped again later opens like any later link", async () => {
    const { count, fetch } = server();
    const hash = `#lineup/sleeper/${SLEEPER}/me`;
    const watchers: (() => void)[] = [];
    const page = fakePage(hash);
    page.addEventListener = ((type: string, f: () => void) => {
      if (type === "hashchange") watchers.push(f);
    }) as never;
    open2(new Store(), fetch, hash, page);
    await waitFor(() => expect(count(`/leagues/${SLEEPER}/lineup`)).toBe(1));
    page.location.hash = hash;
    for (const f of watchers) f();
    await waitFor(() => expect(count(`/leagues/${SLEEPER}/lineup`)).toBe(2));
  });
});
