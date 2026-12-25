/** Another league about to draft, said on the League page (issue #1484), with a moved clock. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import type { MyLeague } from "../src/league/all-leagues";
import { DRAFTS_KEY, keepDrafts, type KeptDraft } from "../src/league/draft-note";
import { ESPN_CHOICE_KEY, rememberEspnLeagues } from "../src/league/load";
import {
  draftLine,
  draftsSoon,
  IDLE_MS,
  OtherDraft,
  readDrafts,
  type Here,
} from "../src/league/OtherDraft";
import { COUNT_KEY } from "../src/league/league-count";
import { forgetWeeks } from "../src/league/AllLeagues";
import { LeagueApp } from "../src/league/LeagueApp";
import { saveChoice } from "../src/league/load";
import { startOn } from "./more-tabs";
import { rememberEspn, rememberPlatform } from "../src/site/league-link";
import { clearSavedLeague } from "../src/site/saved-league";

const NOW = Date.parse("2026-09-01T22:00:00Z");
const HOUR = 3_600_000;
const HERE: Here = { platform: "sleeper", leagueId: "1" };

const draft = (over: Partial<KeptDraft> = {}): KeptDraft => ({
  platform: "sleeper",
  leagueId: "2",
  name: "Sunday Crew",
  draftId: "222",
  start: NOW + 19 * 60_000,
  onNow: false,
  ...over,
});

function store(drafts: readonly KeptDraft[] | null, at = NOW, n = 2): TextStore {
  const kept = new Map<string, string>();
  const made: TextStore = {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => void kept.set(key, value),
  };
  kept.set(COUNT_KEY, JSON.stringify({ n, at: NOW }));
  if (drafts !== null) kept.set(DRAFTS_KEY, JSON.stringify({ at, drafts }));
  return made;
}

beforeEach(() => {
  forgetWeeks();
  vi.useFakeTimers({ now: NOW });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const fetchFn = vi.fn(() => Promise.reject(new Error("offline")));
const onAll = vi.fn();

function show(storage: TextStore, view = "week", platform: Here["platform"] = "sleeper") {
  fetchFn.mockClear();
  return render(
    <OtherDraft
      storage={storage}
      fetch={fetchFn as never}
      serverUrl="https://server.test"
      token="token"
      now={() => Date.now()}
      platform={platform}
      choice={platform === "espn" ? null : { leagueId: "1", name: "Office", username: "me" }}
      view={view}
      onAll={onAll}
    />,
  );
}
// The row's own style element is left out of what it says.
const row = (): string => screen.queryByRole("region")?.querySelector("p")?.textContent ?? "";

describe("the row", () => {
  it("is not there four hours before, and comes in at three", () => {
    show(store([draft({ start: NOW + 4 * HOUR })]));
    expect(row()).toBe("");
    void act(() => void vi.advanceTimersByTime(HOUR));
    expect(row()).toContain("Sunday Crew drafts in 3 h");
  });

  it("counts by the minute, then by the second, then says what was set", () => {
    show(store([draft({ start: NOW + 2 * HOUR })]));
    expect(row()).toContain("drafts in 2 h");
    void act(() => void vi.advanceTimersByTime(HOUR + 41 * 60_000));
    expect(row()).toContain("drafts in 19 min");
    void act(() => void vi.advanceTimersByTime(18 * 60_000));
    expect(row()).toContain("drafts in 60 s");
    void act(() => void vi.advanceTimersByTime(1000));
    expect(row()).toContain("drafts in 59 s");
    void act(() => void vi.advanceTimersByTime(59_000));
    expect(row()).toContain("was set to draft at");
  });

  it("opens the live draft, and has no button without a draft page", () => {
    show(store([draft()]));
    expect(screen.getByRole("link", { name: "Open the draft" }).getAttribute("href")).toBe(
      "../?draft=222",
    );
    cleanup();
    show(store([draft({ platform: "espn", draftId: null })]));
    expect(row()).toContain("Sunday Crew drafts in 19 min");
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("says a draft on now", () => {
    show(store([draft({ onNow: true, start: null })]));
    expect(row()).toContain("Sunday Crew is drafting now");
  });

  it("is gone a day after a date that never happened", () => {
    show(store([draft({ start: NOW - 25 * HOUR })]));
    expect(row()).toBe("");
  });

  it("leaves out the league on the page, but not on all your leagues", () => {
    show(store([draft({ leagueId: "1" })]));
    expect(row()).toBe("");
    cleanup();
    show(store([draft({ leagueId: "1" })]), "leagues");
    expect(row()).toContain("Sunday Crew");
  });

  it("speaks of an ESPN league that isn't the first one listed, before any was picked", () => {
    const storage = store([draft({ platform: "espn", leagueId: "20", draftId: null })]);
    const league = (leagueId: string) => ({ leagueId, season: 2026, readAt: "", name: leagueId });
    const leagues = [league("10"), league("20")] as never;
    rememberEspnLeagues(storage, { kind: "ok", leagues }, "token");
    show(storage, "week", "espn"); // the page shows league 10
    expect(row()).toContain("Sunday Crew drafts in 19 min");
    cleanup();
    storage.setItem(ESPN_CHOICE_KEY, "20");
    show(storage, "week", "espn");
    expect(row()).toBe("");
  });

  it("names the soonest of two and links the other", () => {
    show(store([draft({ leagueId: "3", name: "Later", start: NOW + 2 * HOUR }), draft()]));
    expect(row()).toContain("Sunday Crew drafts in 19 min");
    fireEvent.click(screen.getByRole("button", { name: "and 1 more" }));
    expect(onAll).toHaveBeenCalledOnce();
  });
});

describe("requests", () => {
  const later = async (): Promise<void> => {
    await act(async () => void (await vi.advanceTimersByTimeAsync(IDLE_MS + 1000)));
  };

  it("sends none when every league has drafted", async () => {
    show(store([], NOW - 6 * 24 * HOUR));
    await later();
    expect(fetchFn).not.toHaveBeenCalled();
  });

  it("sends none for a draft weeks away, or for one league", async () => {
    show(store([draft({ start: NOW + 14 * 24 * HOUR })], NOW - HOUR));
    await later();
    expect(fetchFn).not.toHaveBeenCalled();
    cleanup();
    show(store(null, NOW, 1));
    await later();
    expect(fetchFn).not.toHaveBeenCalled();
  });

  it("asks once the page is idle when there is no list, or a near draft's is old", async () => {
    for (const storage of [store(null), store([draft()], NOW - HOUR)]) {
      show(storage);
      await act(async () => void (await vi.advanceTimersByTimeAsync(IDLE_MS - 1)));
      expect(fetchFn).not.toHaveBeenCalled();
      await later();
      await vi.dynamicImportSettled();
      await later();
      expect(fetchFn).toHaveBeenCalled();
      cleanup();
    }
  });
});

describe("on the League page", () => {
  const OFFICE = "1180208371531350016";
  const TOKEN_KEY = "ontheclock.dashboard.v1";
  /** Two leagues on Sleeper, the second about to draft; `listed` edits its row. */
  function league(countAt: number, listed: Record<string, unknown>, hash: string, n = 2) {
    const kept = new Map<string, string>();
    const storage: TextStore = {
      getItem: (key) => kept.get(key) ?? null,
      setItem: (key, value) => void kept.set(key, value),
    };
    storage.setItem(TOKEN_KEY, JSON.stringify({ token: "league-token-0123456789" }));
    if (n > 1) saveChoice(storage, { leagueId: OFFICE, name: "Office", username: "me" });
    storage.setItem(COUNT_KEY, JSON.stringify({ n, at: countAt }));
    const urls: string[] = [];
    const row = (leagueId: string, name: string) => ({
      leagueId,
      name,
      teams: 12,
      guillotine: false,
      status: "in_season",
      draftId: null,
    });
    const rows = [
      row(OFFICE, "Office"),
      { ...row("1180208371531350017", "Sunday Crew"), ...listed },
    ];
    const answer = (url: string) => {
      urls.push(url);
      const found = /users\/me\/leagues/.test(url);
      const body: unknown = found ? rows : url.endsWith("/espn/leagues") ? [] : {};
      return Promise.resolve({
        status: found || url.endsWith("/espn/leagues") ? 200 : 404,
        json: () => Promise.resolve(body),
      });
    };
    location.hash = hash;
    render(
      <LeagueApp serverUrl="https://x.test" storage={storage} fetch={answer} now={Date.now} />,
    );
    return { reads: () => urls.filter((url) => /users\/me\/leagues/.test(url)).length };
  }
  const wait = async (): Promise<void> => {
    // The row's own script is in before the count is read, as it is after a few seconds.
    await vi.dynamicImportSettled();
    await act(async () => void (await vi.advanceTimersByTimeAsync(100)));
    for (let i = 0; i < 3; i += 1) {
      await act(async () => void (await vi.advanceTimersByTimeAsync(IDLE_MS + 1000)));
      await vi.dynamicImportSettled();
    }
  };
  const soon = { status: "pre_draft", draftId: "222", draftStart: NOW + 19 * 60_000 };
  afterEach(() => {
    location.hash = "";
  });

  it("shows the row when the weekly count of leagues does the reading", async () => {
    league(NOW - 8 * 24 * HOUR, soon, "#lineup");
    await wait();
    expect(document.querySelector(".otl-otherdraft")?.textContent).toContain("Sunday Crew drafts");
  });

  it("counts again as soon as a Sleeper username is added", async () => {
    // Counted as one league a moment ago, before this username was typed.
    league(NOW, soon, "", 1);
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: "me" } });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
    await act(async () => void (await vi.advanceTimersByTimeAsync(100)));
    fireEvent.click(screen.getByRole("button", { name: /Office/ }));
    await wait();
    expect(document.querySelector(".otl-otherdraft")?.textContent).toContain("Sunday Crew drafts");
  });

  it("does not count again on a switch between two known ESPN leagues", async () => {
    const kept = new Map<string, string>();
    const storage: TextStore = {
      getItem: (key) => kept.get(key) ?? null,
      setItem: (key, value) => void kept.set(key, value),
    };
    storage.setItem(TOKEN_KEY, JSON.stringify({ token: "league-token-0123456789" }));
    rememberPlatform(storage, "espn");
    rememberEspn(storage, "111");
    const counted = JSON.stringify({ n: 2, at: NOW });
    storage.setItem(COUNT_KEY, counted);
    const rows = ["111", "222"].map((leagueId) => ({
      leagueId,
      name: null,
      season: 2026,
      readAt: "2026-12-24T19:00:00Z",
      teams: 12,
      drafted: true,
      seasonOver: false,
    }));
    const answer = (url: string) =>
      Promise.resolve({
        status: url.endsWith("/api/v1/espn/leagues") ? 200 : 404,
        json: () => Promise.resolve(url.endsWith("/api/v1/espn/leagues") ? rows : {}),
      });
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={storage}
        fetch={answer}
        now={Date.now}
        tabHistory={startOn("lineup")}
      />,
    );
    await act(async () => void (await vi.advanceTimersByTimeAsync(100)));
    fireEvent.click(screen.getByRole("button", { name: "Switch league" }));
    await act(async () => void (await vi.advanceTimersByTimeAsync(100)));
    fireEvent.click(screen.getByRole("button", { name: /League 222/ }));
    await act(async () => void (await vi.advanceTimersByTimeAsync(100)));
    expect(storage.getItem(ESPN_CHOICE_KEY)).toBe("222");
    expect(storage.getItem(COUNT_KEY)).toBe(counted);
  });

  it("reads the list once on Your leagues", async () => {
    const page = league(NOW, soon, "#leagues");
    await wait();
    expect(page.reads()).toBe(1);
  });

  it("stands up to a server that sends no draft start", async () => {
    league(NOW, { status: "pre_draft", draftId: "222" }, "#leagues");
    await wait();
    expect(document.body.textContent).toContain("Sunday Crew");
  });
});

describe("the kept list", () => {
  const league = (over: Partial<MyLeague>): MyLeague => ({
    platform: "sleeper",
    leagueId: "2",
    name: "Sunday Crew",
    username: "me",
    undrafted: true,
    draftAt: NOW,
    draftId: "222",
    over: false,
    readAt: null,
    ...over,
  });

  it("keeps only drafts still to come, and is forgotten on sign-out", () => {
    const storage = store(null);
    const leagues = [league({}), league({ leagueId: "3", undrafted: false })];
    keepDrafts(storage, { leagues, failed: [], needsKey: null }, NOW);
    expect(readDrafts(storage)?.drafts.map((d) => d.leagueId)).toEqual(["2"]);
    clearSavedLeague(storage);
    expect(readDrafts(storage)).toBeNull();
  });

  it("drops anything odd", () => {
    const storage = store(null);
    storage.setItem(DRAFTS_KEY, JSON.stringify({ at: 1, drafts: [null, { draftId: "x" }] }));
    expect(readDrafts(storage)?.drafts).toEqual([]);
    storage.setItem(DRAFTS_KEY, "{");
    expect(readDrafts(storage)).toBeNull();
  });

  it("orders on now first", () => {
    const soon = draftsSoon([draft(), draft({ leagueId: "3", onNow: true })], HERE, NOW);
    expect(soon.map((d) => d.leagueId)).toEqual(["3", "2"]);
    expect(draftLine(draft({ start: NOW + HOUR + 5 * 60_000 }), NOW)).toBe("drafts in 1 h 5 min");
  });
});
