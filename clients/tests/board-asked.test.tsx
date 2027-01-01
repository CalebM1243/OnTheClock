/** The board's list asked for before the page's code is in, and the list drawn a piece at a
 * time without the rest of the page being drawn again (core/early.ts, ui/growing.ts). */
import { act, cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { BOARD_ASKED_KEY, lastBoardPath, rememberBoardPath } from "../src/core/early";
import { BoardApp } from "../src/board/BoardApp";
import { boardPath, type BoardFetch } from "../src/board/load";
import * as strip from "../src/board/TierStrip";
import type { BoardOut, BoardPlayer } from "../src/core/api.gen";
import { firstPaths } from "../src/site/early-start";
import {
  AT_ONCE,
  IDLE_LIMIT_MS,
  PIECE,
  WIDE_PIECE,
  pieceFor,
  screenful,
  whenIdle,
  type IdleWindow,
} from "../src/ui/growing";

beforeEach(() => {
  // Parts of the page that ask by themselves (who is signed in) get no answer here.
  vi.stubGlobal("fetch", () => Promise.reject(new Error("no network in tests")));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  delete (window as IdleWindow).requestIdleCallback;
  delete (window as IdleWindow).cancelIdleCallback;
  vi.useRealTimers();
});

class Memory {
  readonly items = new Map<string, string>();
  writes = 0;
  getItem(key: string): string | null {
    return this.items.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.writes += 1;
    this.items.set(key, value);
  }
  removeItem(key: string): void {
    this.items.delete(key);
  }
}

const PATH = boardPath({ scoring: "ppr", superflex: false, teams: 12, passTd: 4 });

describe("the list's address, kept for the next visit", () => {
  it("is given back as it was kept", () => {
    const store = new Memory();
    expect(lastBoardPath(store)).toBeNull();
    rememberBoardPath(store, PATH);
    expect(lastBoardPath(store)).toBe(PATH);
    expect(store.items.get(BOARD_ASKED_KEY)).toBe(PATH);
  });

  it("is written once, not on every visit that shows the same list", () => {
    const store = new Memory();
    rememberBoardPath(store, PATH);
    rememberBoardPath(store, PATH);
    expect(store.writes).toBe(1);
  });

  it("holds a league's whole shape", () => {
    const store = new Memory();
    const odd = boardPath({
      scoring: "half",
      superflex: true,
      teams: 14,
      passTd: 6,
      tePremium: 0.5,
      slots: { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 2, SUPER_FLEX: 1, K: 1, DEF: 1, BN: 7 },
      pool: "rookies",
    });
    rememberBoardPath(store, odd);
    expect(lastBoardPath(store)).toBe(odd);
  });

  it.each([
    "https://elsewhere.example/api/v1/board?teams=12",
    "//elsewhere.example/api/v1/board?teams=12",
    "/api/v1/account",
    "/api/v1/board/notes",
    "/api/v1/board?teams=12#x",
    "/api/v1/board?a=<script>",
    `/api/v1/board?${"a".repeat(700)}`,
    "",
  ])("is never anything but the board's own route: %s", (path) => {
    const store = new Memory();
    rememberBoardPath(store, path);
    expect(store.writes).toBe(0);
    // Nor when another script or an older version wrote it there.
    store.items.set(BOARD_ASKED_KEY, path);
    expect(lastBoardPath(store)).toBeNull();
  });

  it("is nothing, and no error, where storage is blocked or full", () => {
    const blocked = {
      getItem: (): string | null => {
        throw new Error("blocked");
      },
      setItem: (): void => {
        throw new Error("full");
      },
    };
    expect(lastBoardPath(blocked)).toBeNull();
    expect(() => rememberBoardPath(blocked, PATH)).not.toThrow();
  });
});

describe("what the Prep page asks for first", () => {
  it("is the list it showed last time, and nothing on a first visit", () => {
    const store = new Memory();
    expect(firstPaths("/app/board/", store)).toEqual([]);
    rememberBoardPath(store, PATH);
    expect(firstPaths("/app/board/", store)).toEqual([PATH]);
    // Only there: the other pages don't draw it.
    expect(firstPaths("/app/keepers/", store)).toEqual([]);
    expect(firstPaths("/app/", store)).toEqual([]);
  });
});

/** Ten players to a tier. */
function player(n: number): BoardPlayer {
  return {
    playerId: `sleeper:${n}`,
    name: `Player ${n}`,
    position: n % 2 === 0 ? "RB" : "WR",
    team: "KC",
    points: 300 - n,
    value: 250 - n,
    valueRank: n,
    overallTier: Math.ceil(n / 10),
    positionTier: Math.ceil(n / 20),
    adp: n,
    adpGap: 0,
    label: null,
    adpChange: null,
    injury: null,
    bye: null,
  };
}

function boardOf(count: number): BoardOut {
  return {
    season: "2026",
    scoring: "ppr",
    superflex: false,
    teams: 12,
    passTd: 4,
    historyDays: 30,
    adpUpdatedAt: "2026-12-10T00:00:00Z",
    players: Array.from({ length: count }, (_, i) => player(i + 1)),
  } as unknown as BoardOut;
}

/** A server that answers the list with `status`, and everything else with nothing. */
function server(board: BoardOut, status = 200): { fetch: BoardFetch; asked: string[] } {
  const asked: string[] = [];
  const fetch: BoardFetch = (url) => {
    asked.push(url);
    const list = url.includes("/api/v1/board?");
    return Promise.resolve({
      status: list ? status : 200,
      json: () => Promise.resolve(list ? board : []),
    });
  };
  return { fetch, asked };
}

/** A league whose settings were read on an earlier visit: the list is asked for at once. */
function readLeague(): Memory {
  const store = new Memory();
  store.items.set("ontheclock.dashboard.v1", JSON.stringify({ token: "otc_k", slots: {} }));
  return store;
}

describe("the Prep page", () => {
  it("keeps the address of a list it has shown, exactly as it asked for it", async () => {
    const store = readLeague();
    const { fetch, asked } = server(boardOf(12));
    render(<BoardApp serverUrl="https://otc.example" storage={store} fetch={fetch} />);
    await screen.findByText("Overall tiers", undefined, { timeout: 9000 });
    const kept = lastBoardPath(store);
    expect(kept).not.toBeNull();
    // The early script asks for origin + path: the page must ask for the very same address.
    expect(asked).toContain(`https://otc.example${kept}`);
  }, 12_000);

  it("keeps nothing of a list that failed", async () => {
    const store = readLeague();
    const { fetch, asked } = server(boardOf(12), 503);
    const { container } = render(
      <BoardApp serverUrl="https://otc.example" storage={store} fetch={fetch} />,
    );
    await waitFor(() => expect(asked.some((url) => url.includes("/api/v1/board?"))).toBe(true), {
      timeout: 9000,
    });
    // The answer is in and shown as a failure: no list, and a way to try again.
    await screen.findByRole("button", { name: /again/i }, { timeout: 9000 });
    expect(container.querySelector(".otb-row")).toBeNull();
    expect(lastBoardPath(store)).toBeNull();
  }, 12_000);

  it("draws a long list in pieces without drawing the strip above it again", async () => {
    // The pieces come when the test says the page is idle.
    const idle: (() => void)[] = [];
    const page = window as IdleWindow;
    page.requestIdleCallback = (work) => idle.push(work);
    page.cancelIdleCallback = () => undefined;
    const drawn = vi.spyOn(strip, "TierStrip");
    const store = readLeague();
    const { fetch } = server(boardOf(200));
    const { container } = render(
      <BoardApp serverUrl="https://otc.example" storage={store} fetch={fetch} />,
    );
    await screen.findByText("Overall tiers", undefined, { timeout: 9000 });
    const rows = (): number => container.querySelectorAll(".otb-row").length;
    const first = rows();
    expect(first).toBeLessThan(200);
    const stripDraws = drawn.mock.calls.length;
    expect(stripDraws).toBeGreaterThan(0);
    let pieces = 0;
    while (rows() < 200 && pieces < 50) {
      // The next piece is asked for once the last one has been drawn.
      await waitFor(() => expect(idle.length).toBe(1));
      const next = idle.shift();
      await act(() => next?.());
      pieces += 1;
    }
    expect(rows()).toBe(200);
    expect(pieces).toBeGreaterThan(1);
    // Nothing is asked for once the whole list is in.
    expect(idle).toEqual([]);
    expect(drawn.mock.calls.length).toBe(stripDraws);
  }, 15_000);

  it("tells each tier how many rows it holds, for its height before it is drawn", async () => {
    const store = readLeague();
    const { fetch } = server(boardOf(12));
    const { container } = render(
      <BoardApp serverUrl="https://otc.example" storage={store} fetch={fetch} />,
    );
    await screen.findByText("Overall tiers", undefined, { timeout: 9000 });
    const tiers = [...container.querySelectorAll<HTMLElement>(".otb-tier")];
    expect(tiers.length).toBeGreaterThan(0);
    for (const tier of tiers)
      expect(tier.style.getPropertyValue("--n")).toBe(
        String(tier.querySelectorAll(".otb-row").length),
      );
  }, 12_000);
});

describe("how many rows are drawn with the list", () => {
  it("is what fills the screen and a little more, never more than before", () => {
    expect(screenful(390, 844)).toBe(18); // a phone: one column
    expect(screenful(1366, 768)).toBe(32); // a laptop: two columns
    expect(screenful(1920, 1080)).toBe(AT_ONCE); // three columns: capped
    expect(screenful(320, 480)).toBe(12);
  });

  it("is the old number where the screen's size isn't known", () => {
    expect(screenful(0, 0)).toBe(AT_ONCE);
    expect(screenful(Number.NaN, 800)).toBe(AT_ONCE);
  });

  it("grows by small pieces on a phone and large ones on a computer", () => {
    expect(PIECE).toBeLessThanOrEqual(screenful(320, 480));
    expect(pieceFor(390)).toBe(PIECE);
    expect(pieceFor(759)).toBe(PIECE);
    expect(pieceFor(760)).toBe(WIDE_PIECE);
    expect(pieceFor(0)).toBe(PIECE);
  });
});

describe("work kept for a quiet moment", () => {
  it("waits for the browser to be idle, but not for long, and can be called off", () => {
    const asked: { work: () => void; timeout: number }[] = [];
    const called: number[] = [];
    const page: IdleWindow = {
      requestIdleCallback: (work, options) => asked.push({ work, timeout: options.timeout }),
      cancelIdleCallback: (id) => void called.push(id),
    };
    const work = vi.fn();
    const off = whenIdle(work, page);
    expect(work).not.toHaveBeenCalled();
    expect(asked[0]?.timeout).toBe(IDLE_LIMIT_MS);
    asked[0]?.work();
    expect(work).toHaveBeenCalledTimes(1);
    off();
    expect(called).toEqual([1]);
  });

  it("runs right after the paint where the browser can't say when it is idle", () => {
    vi.useFakeTimers();
    const work = vi.fn();
    whenIdle(work, {});
    expect(work).not.toHaveBeenCalled();
    vi.runAllTimers();
    expect(work).toHaveBeenCalledTimes(1);
    const never = vi.fn();
    whenIdle(never, undefined)();
    vi.runAllTimers();
    expect(never).not.toHaveBeenCalled();
  });
});
