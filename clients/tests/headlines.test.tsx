/** Headlines (#3107): on Player news, in the player view and in This week's line, for a
 * Sleeper league and an ESPN one. Every headline here is made up. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { HeadlineOut, HeadlinesOut, TradeLeagueOut } from "../src/core/api.gen";
import { saveRemembered } from "../src/dashboard/remembered";
import type { LeagueFetch } from "../src/league/load";
import { NewsLine } from "../src/league/NewsLine";
import { InTheNews } from "../src/player/InTheNews";
import { ownersOf } from "../src/teams/owners";
import { toldOf } from "../src/today/HeadlineRows";
import {
  grouped,
  headlinesPath,
  loadHeadlines,
  merged,
  questions,
  silentWords,
} from "../src/today/headlines";
import type { Followed } from "../src/today/mine";
import { headlinesSince, SAME_VISIT_MS } from "../src/today/seen";
import { TodayApp, type TodayProps } from "../src/today/TodayApp";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const HOUR = 3_600_000;
const NOW = Date.parse("2026-12-29T18:00:00Z");
const hoursAgo = (hours: number, now = NOW): string => new Date(now - hours * HOUR).toISOString();

const who = (id: number) => ({
  playerId: String(id),
  espnId: id + 1000,
  name: `Player ${id}`,
  position: "WR",
  team: "DEN",
});
const story = (n: number, players: readonly number[], hours = 1, now = NOW): HeadlineOut => ({
  time: hoursAgo(hours, now),
  site: "si.com",
  title: `Story ${n}`,
  url: `https://www.si.com/nfl/${n}`,
  players: players.map(who),
});
const out = (over: Partial<HeadlinesOut> = {}): HeadlinesOut => ({
  lastRead: hoursAgo(0),
  headlines: [],
  next: null,
  ...over,
});

const answer = (body: unknown, status = 200) => ({ status, json: () => Promise.resolve(body) });
const always =
  (body: unknown, status = 200): LeagueFetch =>
  () =>
    Promise.resolve(answer(body, status));

const league = (platform: "sleeper" | "espn", playerId: string) => ({
  name: "Office",
  owners: ownersOf(
    {
      teams: [
        {
          teamId: "1",
          label: "Me",
          mine: true,
          players: [{ playerId, name: "Player 2", position: "WR", team: "DEN" }],
        },
      ],
    } as unknown as TradeLeagueOut,
    platform,
  ),
  mine: { platform, ids: [playerId] },
});

describe("asking", () => {
  it("writes an address the server can read back", () => {
    expect(headlinesPath({})).toBe("/api/v1/headlines");
    expect(headlinesPath({ players: ["1", "2"], platform: "espn", days: 7 })).toBe(
      "/api/v1/headlines?players=1,2&platform=espn&days=7",
    );
    const before = "2026-12-28T12:00:00+00:00";
    const url = new URL(headlinesPath({ before }), "https://x.test");
    expect(url.searchParams.get("before")).toBe(before);
  });

  it("names nobody twice, sixty at a time, for each site by its own numbers", () => {
    const ids = Array.from({ length: 61 }, (_, i) => String(i));
    const asks = questions(
      [
        { platform: "sleeper", ids },
        { platform: "sleeper", ids: ["0"] },
        { platform: "espn", ids: ["7"] },
      ],
      7,
    );
    expect(asks.map((a) => [a.platform, a.players?.length])).toEqual([
      ["sleeper", 60],
      ["sleeper", 1],
      ["espn", 1],
    ]);
    expect(questions([{ platform: "sleeper", ids: [] }], 7)).toEqual([]);
  });

  it("tells switched off from not read, and links only to https", async () => {
    const read = (fetch: LeagueFetch) => loadHeadlines(fetch, "https://x.test", "key", {});
    expect(await read(always({}, 404))).toBe("off");
    expect(await read(always({}, 500))).toBeNull();
    expect(await read(always([]))).toBeNull();
    expect(await read(() => Promise.reject(new Error("no signal")))).toBeNull();
    const bad = { ...story(2, [1]), url: "javascript:alert(1)" };
    const got = await read(always(out({ headlines: [story(1, [1]), bad, story(3, [])] })));
    expect(got).toEqual(out({ headlines: [story(1, [1])] }));
  });
});

describe("which stand together", () => {
  it("is one story once, and one row for each man and day", () => {
    const all = merged([story(1, [1], 2)], [story(2, [1], 1), story(1, [1], 2)]);
    expect(all.map((h) => h.title)).toEqual(["Story 2", "Story 1"]);
    const groups = grouped([...all, story(3, [1], 30)], () => ({ rank: 2 }));
    expect(groups.map((g) => [g.day, g.headlines.length])).toEqual([
      ["2026-12-29", 2],
      ["2026-12-28", 1],
    ]);
  });

  it.each([
    ["sleeper", "2"],
    ["espn", "1002"],
  ] as const)("puts yours first in a %s league", (platform, id) => {
    const followed: Followed = { leagues: [league(platform, id)], listed: new Set(["3"]) };
    const stories = [story(1, [1], 1), story(3, [3], 2), story(2, [1, 2], 3)];
    const told = toldOf(stories, followed, false);
    expect(told.map((t) => [t.player.playerId, t.at.rank])).toEqual([
      ["2", 0],
      ["3", 1],
      ["1", 2],
    ]);
    expect(toldOf(stories, followed, true).map((t) => t.player.playerId)).toEqual(["2"]);
  });
});

describe("a quiet source", () => {
  it("is said after six hours, with the time", () => {
    expect(silentWords(null, NOW)).toBeNull();
    expect(silentWords(hoursAgo(5.9), NOW)).toBeNull();
    expect(silentWords(hoursAgo(6), NOW)).toMatch(/^No new headlines since .*\d:00 [AP]M\.$/);
    expect(silentWords(hoursAgo(24 * 9), NOW)).toMatch(/since December \d+, /);
  });
});

function open(answers: (url: URL) => { status: number; json: () => Promise<unknown> } | null) {
  const data = new Map<string, string>();
  const storage = {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  };
  saveRemembered(storage, { token: "key", draftId: null, slots: {} });
  const today = {
    today: new Date().toISOString().slice(0, 10),
    days: 7,
    missing: [],
    rows: [],
  };
  const fetch = (address: string) => {
    const url = new URL(address);
    const own = url.pathname === "/api/v1/headlines" ? answers(url) : null;
    return Promise.resolve(own ?? answer(url.pathname === "/api/v1/today" ? today : []));
  };
  render(
    <TodayApp
      serverUrl="https://x.test"
      storage={storage}
      fetch={fetch as unknown as TodayProps["fetch"]}
    />,
  );
}

describe("Player news", () => {
  const START = Date.now();
  const fresh = (n: number, players: readonly number[]) => story(n, players, 0, START - 1000 * n);

  it("shows a title as text, opening the story elsewhere, with the rest behind a button", async () => {
    const nasty = { ...fresh(1, [1]), title: "<img src=x onerror=alert(1)> Player 1 is out" };
    open(() => answer(out({ headlines: [nasty, fresh(2, [1])] })));
    const link = await screen.findByRole("link", { name: nasty.title });
    expect(link.getAttribute("href")).toBe(nasty.url);
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");
    expect(document.querySelector("img[src='x']")).toBeNull();
    expect(screen.queryByText("Story 2")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "1 more about Player 1" }));
    screen.getByText("Story 2");
    expect(screen.getByRole("link", { name: "GDELT Project" }).getAttribute("href")).toBe(
      "https://www.gdeltproject.org/",
    );
    fireEvent.click(screen.getByRole("button", { name: "Headlines" }));
    expect(screen.queryByRole("link", { name: nasty.title })).toBeNull();
    expect(screen.queryByText(/found by the/)).toBeNull();
  });

  it("keeps a long day short, and goes further back on request", async () => {
    const many = Array.from({ length: 12 }, (_, i) => fresh(i, [i]));
    const asked: string[] = [];
    open((url) => {
      asked.push(url.search);
      return url.searchParams.has("before")
        ? answer(out({ headlines: [fresh(99, [0])] }))
        : answer(out({ headlines: many, next: "2026-12-28T12:00:00+00:00" }));
    });
    await screen.findByText("Story 0");
    expect(screen.queryByText("Story 6")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Headlines about 6 more players" }));
    screen.getByText("Story 11");
    fireEvent.click(screen.getByRole("button", { name: "Earlier headlines" }));
    await screen.findByRole("button", { name: "1 more about Player 0" });
    expect(screen.queryByRole("button", { name: "Earlier headlines" })).toBeNull();
    expect(asked.at(-1)).toContain("before=2026-12-28T12%3A00%3A00%2B00%3A00");
  });

  it("says when they can't be read, and nothing when they are switched off", async () => {
    open(() => answer({}, 500));
    await screen.findByText("Couldn't read headlines just now.");
    cleanup();
    open(() => answer({}, 404));
    await screen.findByText(/^Nothing new since/);
    expect(screen.queryByText(/headlines/i)).toBeNull();
  });

  it("says since when the source has been silent", async () => {
    open(() => answer(out({ lastRead: hoursAgo(7, Date.now()), headlines: [fresh(1, [1])] })));
    await screen.findByText(/^No new headlines since /);
  });
});

describe("in the player view", () => {
  const at = (fetch: LeagueFetch, platform: "sleeper" | "espn" = "sleeper") => ({
    at: { fetch, serverUrl: "https://x.test", token: "key", platform, leagueId: "5" },
    playerId: "7",
  });

  // Where the browser can't watch the screen, it asks at once.
  const unwatched = (): void => void vi.stubGlobal("IntersectionObserver", undefined);

  it("shows three, then ten", async () => {
    unwatched();
    const stories = Array.from({ length: 12 }, (_, i) => story(i, [7], i));
    const asked: string[] = [];
    const fetch: LeagueFetch = (url) => {
      asked.push(url);
      return Promise.resolve(answer(out({ headlines: stories })));
    };
    render(<InTheNews {...at(fetch, "espn")} />);
    const part = await screen.findByRole("region", { name: "In the news" });
    expect(within(part).getAllByRole("listitem")).toHaveLength(3);
    fireEvent.click(within(part).getByRole("button", { name: "Show more" }));
    expect(within(part).getAllByRole("listitem")).toHaveLength(10);
    expect(within(part).queryByRole("button")).toBeNull();
    expect(asked).toEqual(["https://x.test/api/v1/headlines?players=7&platform=espn&days=14"]);
  });

  it("is not there without headlines", async () => {
    unwatched();
    const fetch = vi.fn(always(out()));
    const { container } = render(<InTheNews {...at(fetch)} />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    await waitFor(() => expect(container.childElementCount).toBe(0));
  });

  it("asks only once it is near the screen", async () => {
    let near: (() => void) | undefined;
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(tell: (entries: { isIntersecting: boolean }[]) => void) {
          near = () => tell([{ isIntersecting: true }]);
        }
        observe() {}
        disconnect() {}
      },
    );
    const fetch = vi.fn(always(out({ headlines: [story(1, [7])] })));
    render(<InTheNews {...at(fetch)} />);
    await waitFor(() => expect(near).toBeDefined());
    expect(fetch).not.toHaveBeenCalled();
    near?.();
    await screen.findByText("Story 1");
  });
});

const store = () => {
  const kept = new Map<string, string>();
  return {
    getItem: (k: string) => kept.get(k) ?? null,
    setItem: (k: string, v: string) => void kept.set(k, v),
  };
};

describe("since the last visit", () => {
  it("counts from nothing at first, then what was written after it", () => {
    const storage = store();
    const first = out({ lastRead: hoursAgo(5), headlines: [story(1, [1], 6)] });
    expect(headlinesSince(storage, "l", first, NOW)).toEqual([]);
    const next = out({ headlines: [story(2, [1], 1), story(1, [1], 6)] });
    const later = NOW + 2 * SAME_VISIT_MS;
    const titles = (now: number) => headlinesSince(storage, "l", next, now).map((h) => h.title);
    expect(titles(later)).toEqual(["Story 2"]);
    expect(titles(later + 1000)).toEqual(["Story 2"]); // a reload is the same visit
    expect(titles(later + 2 * SAME_VISIT_MS)).toEqual([]);
  });

  it("starts over from a stored value it can't read", () => {
    const storage = store();
    for (const broken of ["{nonsense", "7", '{"base":"soon","latest":3}']) {
      storage.setItem("otc.headlines-seen.l", broken);
      expect(headlinesSince(storage, "l", out({ headlines: [story(1, [1])] }), NOW)).toEqual([]);
    }
  });
});

describe("This week's line", () => {
  it.each([
    ["sleeper", "1"],
    ["espn", "1001"],
  ] as const)("counts headlines about your starters in a %s league", async (platform, id) => {
    const storage = store();
    headlinesSince(storage, `${platform}.1`, out({ lastRead: hoursAgo(5) }), NOW - 5 * HOUR);
    const asked: string[] = [];
    const fetch: LeagueFetch = (url) => {
      asked.push(url);
      const stories = [story(1, [2, 1], 1), story(2, [1], 2)];
      return Promise.resolve(
        url.includes("/headlines")
          ? answer(out({ headlines: stories }))
          : answer({ today: "2026-12-29", days: 7, rows: [], missing: [] }),
      );
    };
    const line = (starters: readonly string[]) => (
      <NewsLine
        {...{ fetch, storage, platform, starters }}
        serverUrl="https://x.test"
        token="t"
        leagueId="1"
        username="me"
        inJobs={new Set<string>()}
        now={() => NOW}
      />
    );
    render(line([id]));
    // Two about one man on one day are one row on Player news, and one here.
    const link = await screen.findByRole("link", { name: "1 change for your players" });
    expect(link.getAttribute("href")).toBe("/app/today/?only=mine");
    expect(asked.some((url) => url.includes(`players=${id}`))).toBe(true);
    cleanup();
    asked.length = 0;
    render(line([]));
    await waitFor(() => expect(asked).toHaveLength(1));
    expect(asked[0]).not.toContain("/headlines");
  });
});
