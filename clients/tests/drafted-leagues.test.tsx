/**
 * A Sleeper league this browser has seen in season doesn't wait for its state on every visit
 * (issue #1073), and one that hasn't drafted is told so by the server when its state came too
 * late to hide the tabs (issue #1228).
 */
import { act, cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { isRememberedDrafted, rememberDrafted } from "../src/league/drafted-leagues";
import { STATE_TIMEOUT_MS } from "../src/league/draft-state";
import { LeagueApp } from "../src/league/LeagueApp";
import { NOT_DRAFTED_TEXT, saveChoice, type LeagueFetch } from "../src/league/load";
import { startOn } from "./more-tabs";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";
const OTHER = "1180208371531350017";
const KEY = "ontheclock.league.drafted.v1";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const reply = (status: number, body: unknown = {}) =>
  Promise.resolve({ status, json: () => Promise.resolve(body) });

function store(drafted: readonly string[] = []): Store {
  const kept = new Store();
  saveChoice(kept, { leagueId: LEAGUE, username: "me", name: "Office" });
  kept.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  if (drafted.length > 0) kept.setItem(KEY, JSON.stringify(drafted));
  return kept;
}

/** `/format` is answered by `format` (a promise, so a test can hold it); the lineup read says
 * what `lineup` says. Every other read is a plain 404. */
function server(
  format: (init: Parameters<LeagueFetch>[1]) => ReturnType<LeagueFetch>,
  lineup = 409,
) {
  const urls: string[] = [];
  const fetch: LeagueFetch = (url, init) => {
    urls.push(url);
    if (url.endsWith("/format")) return format(init);
    if (url.includes("/lineup")) return reply(lineup, { detail: "this league hasn't drafted yet" });
    return reply(404);
  };
  const lineups = (): number => urls.filter((u) => u.includes("/lineup")).length;
  return { urls, fetch, lineups };
}

/** An answer that never comes; only giving up (the abort) ends it. */
const held = (init: Parameters<LeagueFetch>[1]): Promise<never> =>
  new Promise((_, reject) => init.signal?.addEventListener("abort", () => reject(new Error("x"))));

function open(kept: Store, fetch: LeagueFetch) {
  return render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={kept}
      fetch={fetch}
      now={() => 0}
      tabHistory={startOn("lineup")}
    />,
  );
}

describe("a league seen in season is not waited for", () => {
  it("asks for the lineup at once, once, while its state is still on the way", async () => {
    const { fetch, lineups } = server(held);
    open(store([LEAGUE]), fetch);
    await waitFor(() => expect(lineups()).toBe(1));
    expect(screen.queryByText("Reading the league…")).toBeNull();
    await act(() => new Promise((done) => setTimeout(done, 50)));
    expect(lineups()).toBe(1);
  });

  it("still waits for a league it has not seen, and asks for nothing else", async () => {
    const { fetch, lineups } = server(held);
    open(store([OTHER]), fetch);
    expect(await screen.findByText("Reading the league…")).toBeTruthy();
    await act(() => new Promise((done) => setTimeout(done, 50)));
    expect(lineups()).toBe(0);
  });

  it("ends on the season-over card when the state says the season is over", async () => {
    const { fetch } = server(() => reply(200, { status: "complete", name: "Office" }));
    open(store([LEAGUE]), fetch);
    expect(await screen.findByRole("heading", { name: "This season is over" })).toBeTruthy();
  });

  it("keeps a league once its state says it is in season", async () => {
    const kept = store();
    const { fetch } = server(() => reply(200, { status: "in_season", name: "Office" }), 404);
    open(kept, fetch);
    await waitFor(() => expect(isRememberedDrafted(kept, LEAGUE)).toBe(true));
  });

  it("keeps nothing for a league before its draft, an unreadable answer or a dynasty league", async () => {
    for (const answer of [
      () => reply(200, { status: "pre_draft", hasPlayers: false }),
      () => reply(200, { status: "pre_draft", hasPlayers: true }),
      () => reply(500),
      () => reply(200, { status: "soon" }),
    ]) {
      const kept = store();
      const { fetch, urls } = server(answer, 404);
      const view = open(kept, fetch);
      await waitFor(() => expect(urls.some((u) => u.endsWith("/format"))).toBe(true));
      await act(() => new Promise((done) => setTimeout(done, 30)));
      expect(isRememberedDrafted(kept, LEAGUE)).toBe(false);
      view.unmount();
    }
  });
});

describe("the list of leagues seen in season", () => {
  it("keeps the newest 20, newest last, without repeats", () => {
    const kept = new Store();
    for (let n = 0; n < 25; n += 1) rememberDrafted(kept, String(100000 + n));
    rememberDrafted(kept, "100010");
    const ids = JSON.parse(kept.getItem(KEY) ?? "[]") as string[];
    expect(ids).toHaveLength(20);
    expect(ids.at(-1)).toBe("100010");
    expect(new Set(ids).size).toBe(20);
    expect(isRememberedDrafted(kept, "100000")).toBe(false);
  });

  it("ignores what is not a league id, damaged storage and storage that throws", () => {
    const kept = new Store();
    rememberDrafted(kept, "<script>");
    expect(kept.getItem(KEY)).toBeNull();
    kept.setItem(KEY, "{oops");
    expect(isRememberedDrafted(kept, LEAGUE)).toBe(false);
    kept.setItem(KEY, JSON.stringify([5, null, LEAGUE]));
    expect(isRememberedDrafted(kept, LEAGUE)).toBe(true);
    const full = {
      getItem: (): string | null => {
        throw new Error("refused");
      },
      setItem: (): void => {
        throw new Error("full");
      },
    };
    expect(isRememberedDrafted(full, LEAGUE)).toBe(false);
    expect(() => rememberDrafted(full, LEAGUE)).not.toThrow();
    expect(isRememberedDrafted(kept, null)).toBe(false);
  });
});

describe("a league that has not drafted, whose state came too late", () => {
  it("shows the server's calm line, with no advice and nothing to try again", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      const { fetch } = server(held);
      open(store(), fetch);
      expect(await screen.findByText("Reading the league…")).toBeTruthy();
      await vi.advanceTimersByTimeAsync(STATE_TIMEOUT_MS + 100);
      expect(await screen.findByText(NOT_DRAFTED_TEXT)).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });
});
