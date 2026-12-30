/** Answers asked for before the page's code is here, and handed over once (core/early.ts,
 * site/early-start.ts). */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { askEarly, askGuess, EARLY_MS, fetchEarly, forgetEarly } from "../src/core/early";
import { files, nextPages } from "../scripts/early-start-plugin.mjs";
import {
  fetchNext,
  firstPaths,
  hasRoom,
  LANES,
  NEXT,
  openingPart,
  prepareNext,
  QUIET_MS,
} from "../src/site/early-start";
import { SITE_ACCOUNT, SITE_PAGES } from "../src/ui/SiteNav";
import { startEarly } from "../src/site/early-start";

const HERE = "https://app.example";
const KEY = "key-0123456789abcdef";
const LEAGUE = "1180208371531350016";
const sent = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();
const asked = (): string[] => sent.mock.calls.map(([url]) => url);
const withKey = (token = KEY): RequestInit => ({ headers: { Authorization: `Bearer ${token}` } });

beforeEach(() => {
  forgetEarly();
  sent.mockReset();
  sent.mockImplementation((url) => Promise.resolve(new Response(JSON.stringify({ url }))));
  vi.stubGlobal("fetch", sent);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("an answer asked for early", () => {
  it("is handed to the page's own request, and only once", async () => {
    askEarly(HERE, KEY, "/api/v1/stats");
    askEarly(HERE, KEY, "/api/v1/stats");
    const answer = await fetchEarly(`${HERE}/api/v1/stats`, withKey());
    expect(await answer.json()).toEqual({ url: `${HERE}/api/v1/stats` });
    expect(asked()).toHaveLength(1);
    await fetchEarly(`${HERE}/api/v1/stats`, withKey());
    expect(asked()).toHaveLength(2);
  });

  it("is not asked for when the page's own code was here first", async () => {
    await fetchEarly(`${HERE}/api/v1/stats`, withKey());
    askEarly(HERE, KEY, "/api/v1/stats");
    askGuess(HERE, KEY, "/api/v1/stats?scoring=ppr", localStorage);
    expect(asked()).toHaveLength(1);
  });

  it("is never given to another key, or to a request that changes something", async () => {
    askEarly(HERE, KEY, "/api/v1/account");
    await fetchEarly(`${HERE}/api/v1/account`, withKey("another-key-0123456789"));
    expect(asked()).toHaveLength(2);
    askEarly(HERE, KEY, "/api/v1/account");
    await fetchEarly(`${HERE}/api/v1/account`, { ...withKey(), method: "DELETE" });
    expect(sent.mock.lastCall?.[1]?.method).toBe("DELETE");
  });

  it("is found by a request that names only the path", async () => {
    vi.stubGlobal("location", { origin: HERE });
    askEarly(HERE, "", "/auth/me");
    await fetchEarly("/auth/me", { cache: "no-store" });
    expect(asked()).toEqual([`${HERE}/auth/me`]);
  });

  it("is asked for again when it got lost or is too old", async () => {
    sent.mockRejectedValueOnce(new Error("offline"));
    askEarly(HERE, KEY, "/api/v1/stats");
    expect((await fetchEarly(`${HERE}/api/v1/stats`, withKey())).ok).toBe(true);
    expect(asked()).toHaveLength(2);
    forgetEarly(); // the next page
    vi.useFakeTimers({ toFake: ["performance"] });
    askEarly(HERE, KEY, "/api/v1/stats");
    vi.advanceTimersByTime(EARLY_MS + 1);
    await fetchEarly(`${HERE}/api/v1/stats`, withKey());
    expect(asked()).toHaveLength(4);
  });

  it("is given up when the page gives up", async () => {
    sent.mockImplementation(() => new Promise(() => undefined));
    askEarly(HERE, KEY, "/api/v1/stats");
    const stop = new AbortController();
    const answer = fetchEarly(`${HERE}/api/v1/stats`, { ...withKey(), signal: stop.signal });
    stop.abort();
    await expect(answer).rejects.toThrow();
    expect(sent.mock.calls[0]?.[1]?.signal?.aborted).toBe(true);
  });

  it("is shared by the parts that ask what kind of league it is, but a refusal is not", async () => {
    const url = `${HERE}/api/v1/sleeper/leagues/${LEAGUE}/format`;
    const both = await Promise.all([fetchEarly(url, withKey()), fetchEarly(url, withKey())]);
    for (const answer of both) expect(await answer.json()).toEqual({ url });
    expect(asked()).toHaveLength(1);
    forgetEarly();
    sent.mockResolvedValueOnce(new Response("{}", { status: 429 }));
    expect((await fetchEarly(url, withKey())).status).toBe(429);
    expect((await fetchEarly(url, withKey())).status).toBe(200);
  });
});

function store(saved: Record<string, string> = {}) {
  return {
    getItem: (key: string) => saved[key] ?? null,
    setItem: (key: string, value: string) => void (saved[key] = value),
  };
}
const SLEEPER = store({
  "ontheclock.league.v1": JSON.stringify({ leagueId: LEAGUE, username: "me" }),
});
const league = `/api/v1/sleeper/leagues/${LEAGUE}`;

describe("what each page asks for first", () => {
  it("is the chosen league's, by the tab the page opens on", () => {
    const paths = (hash = "", tab: string | null = null): string[] =>
      firstPaths("/app/league/", SLEEPER, hash, tab);
    const all = [`${league}/format`, `${league}/lineup?user=me`, `${league}/waivers?user=me`];
    expect(paths()).toEqual(all);
    expect(paths("", "lineup")).toEqual(all.slice(0, 2));
    expect(paths(`#waivers/sleeper/${LEAGUE}/me`)).toEqual([all[0], all[2]]);
    expect(paths("", "odds")).toEqual(all.slice(0, 1));
    expect(firstPaths("/app/league/", store())).toEqual([]);
  });

  it("is the ESPN list, and the chosen league's own answers", () => {
    const espn = { "ontheclock.league.platform.v1": "espn" };
    expect(firstPaths("/app/league/", store(espn))).toEqual(["/api/v1/espn/leagues"]);
    const chosen = store({ ...espn, "ontheclock.league.espn.v1": "123" });
    expect(firstPaths("/app/league/", chosen, "", "lineup")).toEqual([
      "/api/v1/espn/leagues",
      "/api/v1/espn/leagues/123/lineup",
    ]);
  });

  it("is nothing on a page that asks for nothing at once", () => {
    expect(firstPaths("/app/", SLEEPER)).toEqual([]);
    expect(firstPaths("/app/board/", SLEEPER)).toEqual([]); // until it has shown a list
  });

  const page = (saved: Record<string, string>, pathname = "/app/stats/") =>
    ({
      document,
      localStorage: store(saved),
      location: { origin: HERE, pathname, hash: "" },
      history: { state: null },
    }) as unknown as Window & typeof globalThis;

  it("signed out, only who is there; the key never goes with that question", () => {
    startEarly(page({}));
    expect(asked()).toEqual([`${HERE}/auth/me`]);
    forgetEarly();
    startEarly(page({ "ontheclock.dashboard.v1": JSON.stringify({ token: KEY }) }));
    const [, me, stats] = sent.mock.calls;
    expect(me?.[0]).toBe(`${HERE}/auth/me`);
    expect(JSON.stringify(me?.[1]?.headers)).not.toContain(KEY);
    expect(stats?.[0]).toBe(`${HERE}/api/v1/stats`);
    expect(JSON.stringify(stats?.[1]?.headers)).toContain(KEY);
  });

  it("is left to the page when storage is blocked", () => {
    const blocked = {
      get localStorage(): never {
        throw new Error("blocked");
      },
    } as unknown as Window & typeof globalThis;
    expect(() => startEarly(blocked)).not.toThrow();
    expect(asked()).toEqual([]);
  });
});

describe("the part of a page a visit opens on", () => {
  const league = (hash: string, tab: string | null) => openingPart("/app/league/", "", hash, tab);

  it("is the open tab's, the link's before the one kept", () => {
    expect(league("", null)).toBe("ThisWeek");
    expect(league("", "week")).toBe("ThisWeek");
    expect(league("", "lineup")).toBe("Lineup");
    expect(league("", "trade")).toBe("TradeAnalyzer");
    expect(league("", "leagues")).toBe("AllLeagues");
    expect(league("", "odds")).toBe("odds");
    expect(league("#waivers", "lineup")).toBe("Waivers");
  });

  it("is the panel's on the Draft page only when the address names a draft", () => {
    expect(openingPart("/app/", "", "", null)).toBeNull();
    expect(openingPart("/app/", "?draft=1180", "", null)).toBe("live-part");
    expect(openingPart("/app/board/", "", "", "lineup")).toBeNull();
  });
});

describe("the next page's code", () => {
  it("is left alone on a weak signal or when the device saves data", () => {
    expect(hasRoom(undefined)).toBe(true);
    expect(hasRoom({ effectiveType: "4g" })).toBe(true);
    expect(hasRoom({ effectiveType: "3g" })).toBe(false);
    expect(hasRoom({ effectiveType: "slow-2g" })).toBe(false);
    expect(hasRoom({ effectiveType: "4g", saveData: true })).toBe(false);
  });

  const PAGES = ["/app/league/", "/app/", "/app/board/", "/app/stats/", "/app/account/"];

  function serve(files: Record<string, readonly string[]>): void {
    sent.mockImplementation((url) =>
      Promise.resolve(new Response(url.endsWith("next.json") ? JSON.stringify(files) : "")),
    );
  }

  it("is fetched each file once, and stops at the first failure", async () => {
    serve({ league: ["assets/a.js", "assets/b.js"], main: ["assets/b.js", "assets/c.js"] });
    await fetchNext("/app/", sent as unknown as typeof fetch);
    expect(asked()).toEqual([
      "/app/next.json",
      ...PAGES,
      "/app/assets/a.js",
      "/app/assets/b.js",
      "/app/assets/c.js",
    ]);
    sent.mockReset();
    sent.mockRejectedValue(new Error("offline"));
    await expect(fetchNext("/app/", sent as unknown as typeof fetch)).resolves.toBeUndefined();
    expect(asked()).toHaveLength(1);
  });

  it("asks for a few files of code at a time, never more, and for every one", async () => {
    const names = Array.from({ length: 23 }, (_, at) => `assets/f${at}.js`);
    const waiting: (() => void)[] = [];
    let open = 0;
    let most = 0;
    sent.mockImplementation((url) => {
      if (url.endsWith("next.json"))
        return Promise.resolve(new Response(JSON.stringify({ league: names })));
      if (!url.includes("/assets/")) return Promise.resolve(new Response(""));
      open += 1;
      most = Math.max(most, open);
      return new Promise<Response>((answer) => {
        waiting.push(() => {
          open -= 1;
          answer(new Response(""));
        });
      });
    });
    const done = fetchNext("/app/", sent as unknown as typeof fetch);
    await vi.waitFor(() => expect(waiting).toHaveLength(LANES));
    // The pages went one by one before any code; now the lanes are full and wait.
    expect(asked().slice(0, 6)).toEqual(["/app/next.json", ...PAGES]);
    while (waiting.length > 0) {
      waiting.shift()?.();
      await Promise.resolve();
      await new Promise((turn) => setTimeout(turn, 0));
    }
    await done;
    expect(most).toBe(LANES);
    expect(asked().slice(6).sort()).toEqual(names.map((name) => `/app/${name}`).sort());
  });

  it("asks for no more code once one file could not be had", async () => {
    const names = Array.from({ length: 40 }, (_, at) => `assets/f${at}.js`);
    sent.mockImplementation((url) =>
      url.endsWith("next.json")
        ? Promise.resolve(new Response(JSON.stringify({ league: names })))
        : url.endsWith("f1.js")
          ? Promise.reject(new Error("offline"))
          : Promise.resolve(new Response("")),
    );
    await expect(fetchNext("/app/", sent as unknown as typeof fetch)).resolves.toBeUndefined();
    // Only what the lanes had already asked for when the failure came back.
    expect(asked().filter((url) => url.includes("/assets/")).length).toBeLessThanOrEqual(2 * LANES);
  });

  it("is the bar's five places and no other, the page a person is on left out", async () => {
    const bar = [...SITE_PAGES.slice(0, 4).map((section) => section.href), SITE_ACCOUNT.href];
    expect([...PAGES].sort()).toEqual([...bar].sort());
    expect(NEXT.map(([address]) => `/app/${address}`)).toEqual(PAGES);
    for (const here of PAGES) {
      sent.mockClear();
      serve({});
      await fetchNext("/app/", sent as unknown as typeof fetch, here);
      expect(asked()).toEqual(["/app/next.json", ...PAGES.filter((page) => page !== here)]);
    }
    // A page that isn't on the bar (Practice, Keepers) fetches all five.
    sent.mockClear();
    await fetchNext("/app/", sent as unknown as typeof fetch, "/app/keepers/");
    expect(asked()).toEqual(["/app/next.json", ...PAGES]);
  });

  it("asks for a page the browser's ordinary way, and for code only if it has none", async () => {
    serve({ board: ["assets/board.js"], stats: ["assets/stats.js"], account: ["assets/acc.js"] });
    await fetchNext("/app/", sent as unknown as typeof fetch, "/app/league/");
    const how = new Map(sent.mock.calls.map(([url, init]) => [url, init]));
    // A fresh copy answers without the server; an old one is asked for again.
    expect(how.get("/app/board/")).toEqual({ priority: "low" });
    expect(how.get("/app/")).toEqual({ priority: "low" });
    for (const file of ["board", "stats", "acc"])
      expect(how.get(`/app/assets/${file}.js`)).toEqual({ priority: "low", cache: "force-cache" });
    // The pages come before any code: they are small and each saves a round trip.
    expect(asked().indexOf("/app/account/")).toBeLessThan(asked().indexOf("/app/assets/board.js"));
  });

  it("fetches no code after a page that could not be reached", async () => {
    sent.mockImplementation((url) =>
      url.endsWith("next.json")
        ? Promise.resolve(new Response(JSON.stringify({ league: ["assets/a.js"] })))
        : url.endsWith("/board/")
          ? Promise.reject(new Error("offline"))
          : Promise.resolve(new Response("")),
    );
    await expect(
      fetchNext("/app/", sent as unknown as typeof fetch, "/app/stats/"),
    ).resolves.toBeUndefined();
    expect(asked()).toEqual(["/app/next.json", "/app/league/", "/app/", "/app/board/"]);
    sent.mockReset();
    sent.mockResolvedValue(new Response("", { status: 503 }));
    await fetchNext("/app/", sent as unknown as typeof fetch);
    expect(asked()).toEqual(["/app/next.json"]);
  });

  it("lists each bar page's files, parts only for This week and the draft page", () => {
    const chunk = (name: string, imports: string[] = [], dynamicImports: string[] = []) => ({
      type: "chunk",
      name,
      fileName: `assets/${name}-1.js`,
      imports,
      dynamicImports,
    });
    const bundle = Object.fromEntries(
      [
        chunk("league", ["assets/shared-1.js"], ["assets/Lineup-1.js", "assets/sheets-1.js"]),
        chunk("main", ["assets/shared-1.js"], ["assets/live-part-1.js", "assets/FrontPage-1.js"]),
        chunk("board", ["assets/shared-1.js"], ["assets/compare-1.js"]),
        chunk("stats", ["assets/chart-1.js"]),
        chunk("account"),
        chunk("guide"),
        chunk("Jump", ["assets/find-1.js"]),
        chunk("find"),
        ...["shared", "Lineup", "sheets", "live-part", "FrontPage", "compare", "chart"].map(
          (name) => chunk(name),
        ),
      ].map((one) => [one.fileName, one]),
    );
    const pages = nextPages(bundle);
    expect(Object.keys(pages)).toEqual(NEXT.map(([, name]) => name));
    // The search box's come first: any page can open it.
    expect(pages.league).toEqual([
      "assets/Jump-1.js",
      "assets/find-1.js",
      "assets/league-1.js",
      "assets/shared-1.js",
      "assets/Lineup-1.js",
    ]);
    expect(pages.main).toEqual(["assets/main-1.js", "assets/shared-1.js", "assets/live-part-1.js"]);
    expect(pages.board).toEqual(["assets/board-1.js", "assets/shared-1.js"]);
    expect(pages.stats).toEqual(["assets/stats-1.js", "assets/chart-1.js"]);
    expect(pages.account).toEqual(["assets/account-1.js"]);
    expect(files(bundle, "nothing")).toEqual([]);
  });

  function visit(at: { known: boolean; pathname?: string; draftId?: string | null }): void {
    vi.useFakeTimers();
    prepareNext({
      navigator: {},
      setTimeout,
      document: { readyState: "complete", documentElement: { hasAttribute: () => at.known } },
      location: { pathname: at.pathname ?? "/app/stats/" },
      localStorage: store({
        "ontheclock.dashboard.v1": JSON.stringify({ token: KEY, draftId: at.draftId ?? null }),
      }),
    } as unknown as Window & typeof globalThis);
    vi.advanceTimersByTime(QUIET_MS - 1);
    expect(asked()).toEqual([]);
    vi.advanceTimersByTime(1);
  }

  it("waits until the page has been still, and is only for someone who has been here", () => {
    visit({ known: true });
    expect(asked()).toEqual(["/app/next.json"]);
    sent.mockClear();
    visit({ known: false });
    expect(asked()).toEqual([]);
  });

  it("never shares the line with a live draft", () => {
    visit({ known: true, pathname: "/app/", draftId: "123456789012345678" });
    expect(asked()).toEqual([]);
    visit({ known: true, pathname: "/app/" });
    expect(asked()).toEqual(["/app/next.json"]);
  });
});
