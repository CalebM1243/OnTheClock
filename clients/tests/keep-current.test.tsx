/**
 * An open Lineup page stays current (issue #1001) and an ESPN league list that is lost
 * is not "your last visit is over a week old" (issue #1002). Time is moved by hand:
 * no test waits for real.
 */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut } from "../src/core/api.gen";
import { Lineup } from "../src/league/Lineup";
import { COUNT_KEY } from "../src/league/league-count";
import { LeagueApp } from "../src/league/LeagueApp";
import { clockText } from "../src/league/keep-current";
import type { LeagueFetch } from "../src/league/load";
import { startOn } from "./more-tabs";
import { loadTabs } from "../src/league/later-tabs";

// Time stands still in these tests: the tabs are here from the start.
beforeAll(loadTabs);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";
const SERVER = "https://ontheclock.example";
const START = Date.parse("2026-12-27T15:50:00Z"); // 9:50 AM Central, Sunday
const MIN = 60_000;

function player(name: string, injury: string | null = null): LineupPlayerOut {
  return {
    playerId: name,
    name,
    position: "RB",
    team: "ATL",
    injury,
    projected: 10.9,
    low: 3,
    high: 18,
    locked: false,
    rain: false,
    counted: null,
  };
}

const BASE: LineupOut = {
  week: 16,
  team: "Little Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.5,
  oddsBest: 0.5,
  oddsIfTheyFix: null,
  pointsSet: 100,
  pointsBest: 100,
  weeklySource: "sleeper",
  opponentPoints: 100,
  holes: [],
  changes: [],
  upside: null,
  closeCalls: [],
  best: [{ slot: "RB", player: player("Bijan Robinson", "Questionable") }],
  projectionsAt: new Date(START).toISOString(),
  rainPending: false,
};
const RULED_OUT: LineupOut = {
  ...BASE,
  holes: [
    {
      slot: "RB",
      player: player("Bijan Robinson", "Out"),
      reason: "Out",
      fix: {
        start: player("Devin Singletary"),
        sit: null,
        pointsChange: 9,
        oddsChange: 0.1,
        moves: [],
      },
    },
  ],
};

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

function visibility(state: "visible" | "hidden"): void {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  document.dispatchEvent(new Event("visibilitychange"));
}

/** A server whose lineup answer the test steers; `refuse` makes the next N reads fail. */
function server() {
  const state = { body: BASE, refuse: 0, urls: [] as string[] };
  const fetch: LeagueFetch = (url) => {
    state.urls.push(url);
    if (url.includes("/waivers")) return Promise.resolve(answer(404));
    if (state.refuse > 0) {
      state.refuse -= 1;
      return Promise.reject(new Error("offline"));
    }
    return Promise.resolve(answer(200, state.body));
  };
  return { state, fetch };
}

function open(fetch: LeagueFetch, leagueId = LEAGUE) {
  const props = {
    serverUrl: SERVER,
    token: TOKEN,
    platform: "sleeper" as const,
    username: "me",
    now: () => Date.now(),
    fetch,
  };
  const view = render(<Lineup {...props} leagueId={leagueId} />);
  return { ...view, again: (id: string) => view.rerender(<Lineup {...props} leagueId={id} />) };
}

async function time(ms: number): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

beforeEach(() => {
  vi.useFakeTimers({
    toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "Date"],
  });
  vi.setSystemTime(START);
  visibility("visible");
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  visibility("visible");
});

describe("an open Lineup page reads again (#1001)", () => {
  it("after an hour asleep, asks once by itself and puts the starter ruled out under Fix first", async () => {
    const { state, fetch } = server();
    open(fetch);
    await time(0);
    expect(screen.queryByText("Fix first")).toBeNull();
    expect(state.urls.filter((u) => u.includes("/lineup"))).toHaveLength(1);

    visibility("hidden");
    state.body = RULED_OUT;
    await time(65 * MIN);
    expect(state.urls.filter((u) => u.includes("/lineup"))).toHaveLength(1); // nothing while hidden
    visibility("visible");
    await time(0);
    expect(state.urls.filter((u) => u.includes("/lineup"))).toHaveLength(2);
    expect(screen.getByText("Fix first")).toBeTruthy();
    expect(screen.getByText(/Devin Singletary/)).toBeTruthy();
  });

  it("keeps the old lineup, says so with its time, and tries again by itself", async () => {
    const { state, fetch } = server();
    open(fetch);
    await time(0);
    visibility("hidden");
    state.body = RULED_OUT;
    await time(65 * MIN);
    state.refuse = 2; // the phone woke before its connection did
    visibility("visible");
    await time(0);
    const warning = screen.getByRole("alert").textContent ?? "";
    expect(warning).toContain("Couldn't get a newer lineup.");
    expect(warning).toContain(clockText(START));
    expect(screen.queryByText("Fix first")).toBeNull(); // old lineup still on screen
    expect(screen.getByRole("heading", { name: "Week 16 lineup" })).toBeTruthy();
    await time(5_000); // second try, refused too
    expect(screen.getByRole("alert")).toBeTruthy();
    await time(15_000); // third try, answered
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText("Fix first")).toBeTruthy();
  });

  it("keeps the lineup when Refresh finds the server unreachable", async () => {
    const { state, fetch } = server();
    open(fetch);
    await time(0);
    state.refuse = 1;
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await time(0);
    expect(screen.getByRole("heading", { name: "Week 16 lineup" })).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("Couldn't get a newer lineup.");
    expect(screen.queryByText("Working out your lineup…")).toBeNull();
  });

  it("says it is checking while Refresh is on its way", async () => {
    let release: (a: ReturnType<typeof answer>) => void = () => undefined;
    let calls = 0;
    const fetch: LeagueFetch = (url) => {
      if (url.includes("/waivers")) return Promise.resolve(answer(404));
      calls += 1;
      if (calls === 1) return Promise.resolve(answer(200, BASE));
      return new Promise((resolve) => (release = resolve));
    };
    open(fetch);
    await time(0);
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await time(0);
    expect(document.querySelector(".otl-freshness")?.textContent).toBe(
      `Checking for newer news. This is from ${clockText(START)}.`,
    );
    await act(() => release(answer(200, RULED_OUT)));
    await time(0);
    expect(document.querySelector(".otl-freshness")).toBeNull();
    expect(screen.getByText("Fix first")).toBeTruthy();
  });

  it("sends nothing after 30 seconds away, and nothing while hidden for an hour", async () => {
    const { state, fetch } = server();
    open(fetch);
    await time(0);
    visibility("hidden");
    await time(30_000);
    visibility("visible");
    await time(0);
    expect(state.urls.filter((u) => u.includes("/lineup"))).toHaveLength(1);
    visibility("hidden");
    await time(60 * MIN);
    expect(state.urls.filter((u) => u.includes("/lineup"))).toHaveLength(1);
  });

  it("reads every 5 minutes while visible", async () => {
    const { state, fetch } = server();
    open(fetch);
    await time(0);
    await time(5 * MIN + 100);
    expect(state.urls.filter((u) => u.includes("/lineup"))).toHaveLength(2);
    await time(5 * MIN);
    expect(state.urls.filter((u) => u.includes("/lineup"))).toHaveLength(3);
  });

  it("sends one request for visibilitychange, pageshow and online together", async () => {
    const { state, fetch } = server();
    open(fetch);
    await time(0);
    visibility("hidden");
    await time(10 * MIN);
    await act(() => {
      visibility("visible");
      window.dispatchEvent(new Event("pageshow"));
      window.dispatchEvent(new Event("online"));
    });
    await time(0);
    expect(state.urls.filter((u) => u.includes("/lineup"))).toHaveLength(2);
  });

  const about = (): string => document.querySelector(".ots-about summary")?.textContent ?? "";

  it("counts the age up each minute", async () => {
    const { fetch } = server();
    open(fetch);
    await time(0);
    expect(about()).toBe("About these numbers · updated just now");
    await time(MIN + 100);
    expect(about()).toBe("About these numbers · updated 1 min ago");
  });

  it("says beside Refresh that it is checking, then for a minute that it has", async () => {
    let release: (a: ReturnType<typeof answer>) => void = () => undefined;
    let calls = 0;
    const fetch: LeagueFetch = (url) => {
      if (url.includes("/waivers")) return Promise.resolve(answer(404));
      calls += 1;
      if (calls === 1) return Promise.resolve(answer(200, BASE));
      return new Promise((resolve) => (release = resolve));
    };
    open(fetch);
    await time(0);
    const refresh = screen.getByRole("button", { name: "Refresh" });
    fireEvent.click(refresh);
    await time(0);
    expect(about()).toBe("About these numbers · checking for news");
    expect(refresh.getAttribute("data-busy")).toBe("true");
    await act(() => release(answer(200, BASE)));
    await time(0);
    expect(about()).toBe("About these numbers · checked just now");
    expect(refresh.getAttribute("data-busy")).toBe("false");
    await time(MIN + 100);
    expect(about()).toMatch(/^About these numbers · updated \d+ min ago$/);
  });

  it("never lets an answer for the league before a switch land on the new one", async () => {
    let first: (a: ReturnType<typeof answer>) => void = () => undefined;
    const fetch: LeagueFetch = (url) => {
      if (url.includes("/waivers")) return Promise.resolve(answer(404));
      if (url.includes(`/${LEAGUE}/`)) return new Promise((resolve) => (first = resolve));
      return Promise.resolve(answer(200, { ...BASE, team: "Other Team" }));
    };
    const view = open(fetch);
    await time(0);
    view.again("999999");
    await time(0);
    expect(screen.getByRole("heading", { name: "Week 16 lineup" })).toBeTruthy();
    await act(() => first(answer(200, { ...BASE, week: 3 })));
    await time(0);
    expect(screen.getByRole("heading", { name: "Week 16 lineup" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Week 3 lineup" })).toBeNull();
  });

  it("stops every timer when the tab is left", async () => {
    const { state, fetch } = server();
    const view = open(fetch);
    await time(0);
    view.unmount();
    await time(60 * MIN);
    expect(state.urls.filter((u) => u.includes("/lineup"))).toHaveLength(1);
  });

  it("an answer that is not a failure replaces what is shown: signed out", async () => {
    let signedOut = false;
    const { fetch } = server();
    const wrapped: LeagueFetch = (url, init) =>
      signedOut && url.includes("/lineup") ? Promise.resolve(answer(401)) : fetch(url, init);
    open(wrapped);
    await time(0);
    signedOut = true;
    visibility("hidden");
    await time(10 * MIN);
    visibility("visible");
    await time(0);
    expect(screen.queryByRole("heading", { name: "Week 16 lineup" })).toBeNull();
    expect(screen.queryByText(/Couldn't get a newer lineup/)).toBeNull();
  });
});

describe("the Waivers tab keeps current too (#1001)", () => {
  const ADVICE = {
    week: 16,
    roster: [],
    moves: [],
    starters: [],
    trending: [],
    alerts: [],
    streams: [],
    newsWindow: "game day",
    refreshSeconds: 300,
    projectionsAt: new Date(START).toISOString(),
    budgetLeft: null,
    irReturns: [],
    lockHold: false,
  };

  function app(fetch: LeagueFetch) {
    const store = new Map<string, string>();
    const storage = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
    };
    storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    storage.setItem(COUNT_KEY, JSON.stringify({ n: 1, at: Date.now() })); // counted already
    storage.setItem(
      "ontheclock.league.v1",
      JSON.stringify({ leagueId: LEAGUE, username: "me", name: "Test league" }),
    );
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={storage}
        fetch={fetch}
        now={() => Date.now()}
        tabHistory={startOn("waivers")}
      />,
    );
  }

  it("reads again on waking, and a lost read hides the 'checked every' line and says so", async () => {
    let calls = 0;
    let down = false;
    const fetch: LeagueFetch = (url) => {
      // The draft gate's own state read is not a Waivers read, nor are the team pictures.
      if (url.endsWith("/pictures")) return Promise.resolve(answer(200, { pictures: {} }));
      if (url.includes("/format")) return Promise.resolve(answer(200, { status: "in_season" }));
      // Nor is the free players card's read, made with the page: lost here (a 404), which
      // it says in place and not as a second alert.
      // Nor are the lists of leagues, counted quietly after a while.
      if (!url.includes("/waivers")) return Promise.resolve(answer(404, {}));
      calls += 1;
      return down ? Promise.reject(new Error("offline")) : Promise.resolve(answer(200, ADVICE));
    };
    app(fetch);
    // The draft gate's own read comes first, then the page's.
    await time(10);
    await time(10);
    await time(10);
    expect(screen.getByText(/injury news is checked every 5 min/)).toBeTruthy();
    visibility("hidden");
    await time(65 * MIN);
    down = true;
    visibility("visible");
    await time(0);
    expect(calls).toBe(2);
    expect(screen.getByRole("alert").textContent).toContain("Couldn't get newer moves.");
    expect(screen.queryByText(/injury news is checked every/)).toBeNull();
    expect(screen.getByText("Week 16 waiver moves")).toBeTruthy();
  });
});

describe("the edges of the rules (#1001)", () => {
  const lineupReads = (urls: string[]): number => urls.filter((u) => u.includes("/lineup")).length;

  it("wakes at the 2-minute line: 1 min 59 s sends nothing, 2 min 1 s sends one", async () => {
    const { state, fetch } = server();
    open(fetch);
    await time(0);
    visibility("hidden");
    await time(119_000);
    visibility("visible");
    await time(0);
    expect(lineupReads(state.urls)).toBe(1);
    visibility("hidden");
    await time(2_000); // 2 min 1 s since the answer arrived
    visibility("visible");
    await time(0);
    expect(lineupReads(state.urls)).toBe(2);
  });

  it("tries again at 5 s, then 15 s, then at the 5-minute pace", async () => {
    const { state, fetch } = server();
    open(fetch);
    await time(0);
    visibility("hidden");
    await time(10 * MIN);
    state.refuse = 3;
    visibility("visible");
    await time(0);
    expect(lineupReads(state.urls)).toBe(2); // wake read, refused
    await time(4_900);
    expect(lineupReads(state.urls)).toBe(2);
    await time(200);
    expect(lineupReads(state.urls)).toBe(3); // at 5 s, refused
    await time(14_800);
    expect(lineupReads(state.urls)).toBe(3);
    await time(300);
    expect(lineupReads(state.urls)).toBe(4); // at 15 s later, refused
    await time(5 * MIN - 1_000);
    expect(lineupReads(state.urls)).toBe(4);
    await time(2_000);
    expect(lineupReads(state.urls)).toBe(5); // then the 5-minute pace, answered
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("hiding the page does not read, even with an old answer", async () => {
    const { state, fetch } = server();
    open(fetch);
    await time(0);
    vi.setSystemTime(START + 10 * MIN); // the answer is old; no timer has run yet
    visibility("hidden");
    await time(0);
    expect(lineupReads(state.urls)).toBe(1);
  });

  for (const event of ["pageshow", "online"]) {
    it(`${event} on its own reads once when the answer is old`, async () => {
      const { state, fetch } = server();
      open(fetch);
      await time(0);
      vi.setSystemTime(START + 10 * MIN);
      await act(() => {
        window.dispatchEvent(new Event(event));
      });
      await time(0);
      expect(lineupReads(state.urls)).toBe(2);
    });
  }

  it("a quiet 5-minute read says nothing; waking and Refresh say 'Checking'", async () => {
    let calls = 0;
    let release: (a: ReturnType<typeof answer>) => void = () => undefined;
    const fetch: LeagueFetch = (url) => {
      if (url.includes("/waivers")) return Promise.resolve(answer(404));
      calls += 1;
      return calls >= 2
        ? new Promise((resolve) => (release = resolve))
        : Promise.resolve(answer(200, BASE));
    };
    open(fetch);
    await time(0);
    await time(5 * MIN + 100); // the poll's read is on its way
    expect(calls).toBe(2);
    expect(document.querySelector(".otl-freshness")).toBeNull();
    await act(() => release(answer(200, BASE)));
    await time(0);
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await time(0);
    expect(document.querySelector(".otl-freshness")?.textContent).toContain(
      "Checking for newer news",
    );
  });

  it("a first read that fails shows the problem, not the 'newer lineup' line", async () => {
    const { state, fetch } = server();
    state.refuse = 1;
    open(fetch);
    await time(0);
    expect(screen.getByRole("alert").textContent).toContain("We can't connect");
    expect(screen.queryByText(/Couldn't get a newer lineup/)).toBeNull();
  });
});

describe("a first read that never comes back (#1007)", () => {
  it("offers Try again at 15 seconds; it drops the first request and ignores its late answer", async () => {
    const releases: Array<(a: ReturnType<typeof answer>) => void> = [];
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      if (url.includes("/waivers")) return Promise.resolve(answer(404));
      urls.push(url);
      return new Promise((resolve) => releases.push(resolve));
    };
    open(fetch);
    await time(14_999);
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    await time(1);
    expect(screen.getByRole("status").textContent).toContain(
      "Still waiting. Your signal may be weak.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await time(0);
    expect(urls).toHaveLength(2);
    // The second request is answered; then the first one's late answer arrives.
    await act(() =>
      releases[1]?.(answer(200, { ...BASE, best: [{ slot: "RB", player: player("Second Try") }] })),
    );
    await time(0);
    expect(document.body.textContent).toContain("Second Try");
    await act(() =>
      releases[0]?.(answer(200, { ...BASE, best: [{ slot: "RB", player: player("Late First") }] })),
    );
    await time(0);
    expect(document.body.textContent).toContain("Second Try");
    expect(document.body.textContent).not.toContain("Late First");
  });
});
