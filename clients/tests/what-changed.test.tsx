/** Saying what is new when an open Lineup page's answer is replaced (issue #1015). */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut, LineupSwapOut, WaiverAdvice } from "../src/core/api.gen";
import { LeagueApp } from "../src/league/LeagueApp";
import { clockText, sinceText } from "../src/core/clock";
import { Lineup } from "../src/league/Lineup";
import { savePlatform, type LeagueFetch } from "../src/league/load";
import { startOn } from "./more-tabs";
import {
  WhatChanged,
  lineupItemHolds,
  waiverItemHolds,
  whatChanged,
  whatChangedWaivers,
  type Item,
} from "../src/league/what-changed";
import { loadTabs } from "../src/league/later-tabs";

// Time stands still in these tests: the tabs are here from the start.
beforeAll(loadTabs);

const START = Date.parse("2026-12-27T15:50:00Z");
const MIN = 60_000;

function player(name: string, injury: string | null = null): LineupPlayerOut {
  return {
    playerId: name,
    name,
    position: "RB",
    team: "ATL",
    injury,
    projected: 10,
    low: 3,
    high: 18,
    locked: false,
    rain: false,
    counted: null,
  };
}

const swap = (start: string | null, sit: string | null): LineupSwapOut => ({
  start: start === null ? null : player(start),
  sit: sit === null ? null : player(sit),
  pointsChange: 3,
  oddsChange: 0.02,
  moves: [],
});

const hole = (name: string | null, reason = "Out") => ({
  slot: "RB",
  player: name === null ? null : player(name, reason),
  reason,
  fix: null,
});

const BASE: LineupOut = {
  week: 16,
  team: "Little Lambs",
  autoSubs: [],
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

const texts = (items: readonly Item[]): string[] => items.map((item) => item.text);

describe("whatChanged", () => {
  it("names a starter newly ruled out, and the Do now card is where Show me goes", () => {
    const found = whatChanged(BASE, { ...BASE, holes: [hole("Bijan Robinson")] });
    expect(found).toEqual([
      {
        key: "hole:Bijan Robinson",
        text: "Bijan Robinson is Out",
        target: "otl-lineup-holes",
        who: [expect.objectContaining({ playerId: "Bijan Robinson" })],
      },
    ]);
  });

  it("names a new empty spot", () => {
    expect(texts(whatChanged(BASE, { ...BASE, holes: [hole(null)] }))).toEqual(["RB is empty"]);
  });

  it("names a new change to make, and points to Changes to make", () => {
    const found = whatChanged(BASE, { ...BASE, changes: [swap("Denzel Boston", "Devaughn Vele")] });
    expect(texts(found)).toEqual(["start Denzel Boston, sit Devaughn Vele"]);
    expect(found[0]?.target).toBe("otl-lineup-changes");
  });

  it("says nothing when only points or odds moved", () => {
    expect(whatChanged(BASE, { ...BASE, pointsSet: 90, oddsSet: 0.3, oddsBest: 0.4 })).toEqual([]);
  });

  it("says nothing when a hole went away, or one that was there stays", () => {
    const had = { ...BASE, holes: [hole("Bijan Robinson")], changes: [swap("A", "B")] };
    expect(whatChanged(had, BASE)).toEqual([]);
    expect(whatChanged(had, { ...had, pointsSet: 80 })).toEqual([]);
  });

  it("says nothing for another week or team", () => {
    const out = { ...BASE, holes: [hole("Bijan Robinson")] };
    expect(whatChanged(BASE, { ...out, week: 17 })).toEqual([]);
    expect(whatChanged(BASE, { ...out, team: "Other" })).toEqual([]);
  });

  it("names injuries first, two at most, then 'and 1 more'", () => {
    const after = {
      ...BASE,
      holes: [hole("Bijan Robinson")],
      changes: [swap("A", "B"), swap("C", "D")],
    };
    const found = whatChanged(BASE, after);
    expect(found).toHaveLength(3);
    expect(found[0]?.text).toBe("Bijan Robinson is Out");
    render(<WhatChanged news={{ items: found, since: START }} now={START} onDismiss={() => {}} />);
    expect(document.querySelector(".otl-whatsnew")?.textContent).toContain(
      "Bijan Robinson is Out, start A, sit B and 1 more.",
    );
    cleanup();
  });

  it("tells two empty spots of one name apart, so filling one keeps only the other", () => {
    const two = { ...BASE, holes: [hole(null), hole(null)] };
    const found = whatChanged(BASE, two);
    expect(found.map((item) => item.key)).toEqual(["empty:RB#0", "empty:RB#1"]);
    const one = { ...BASE, holes: [hole(null)] };
    expect(lineupItemHolds(found[0] as Item, one)).toBe(true);
    expect(lineupItemHolds(found[1] as Item, one)).toBe(false);
  });
});

describe("what the line keeps and how it is read", () => {
  const mk = (key: string, text: string, target = "otl-lineup-holes"): Item => ({
    key,
    text,
    target,
  });

  it("shows a kept item with the older 'since' time, in the status region that speaks only for additions", () => {
    const news = { items: [mk("hole:a", "A is Out")], since: START };
    render(<WhatChanged news={news} now={START + MIN} onDismiss={() => {}} />);
    const region = document.querySelector(".otl-whatsnew");
    expect(region?.getAttribute("aria-relevant")).toBe("additions");
    expect(region?.getAttribute("role")).toBe("status");
    expect(region?.textContent).toContain(`New since ${clockText(START)}: A is Out.`);
    cleanup();
  });

  it("names the day from Saturday 7:34 PM to Sunday 10:35 AM", () => {
    const sat = new Date(2026, 11, 26, 19, 34).getTime();
    const sun = new Date(2026, 11, 27, 10, 35).getTime();
    expect(sinceText(sat, sun)).toBe(`Sat ${clockText(sat)}`);
  });

  it("Show me goes to the item's own heading, then to a fallback when none is there", () => {
    const host = document.createElement("div");
    document.body.append(host);
    for (const id of ["otl-lineup-holes", "otl-lineup-changes", "otl-lineup-best"]) {
      const heading = document.createElement("h2");
      heading.id = id;
      heading.tabIndex = -1;
      heading.scrollIntoView = () => undefined;
      document.body.append(heading);
    }
    const items = [mk("swap:a>b", "start A, sit B", "otl-lineup-changes")];
    render(<WhatChanged news={{ items, since: START }} now={START} onDismiss={() => {}} />, {
      container: host,
    });
    fireEvent.click(screen.getByRole("button", { name: "Show me" }));
    expect(document.activeElement?.id).toBe("otl-lineup-changes"); // its own, not Do now
    document.getElementById("otl-lineup-changes")?.remove();
    fireEvent.click(screen.getByRole("button", { name: "Show me" }));
    expect(document.activeElement?.id).toBe("otl-lineup-holes"); // the first fallback
    cleanup();
    for (const el of document.querySelectorAll("h2")) el.remove();
    host.remove();
  });

  it("sorts injuries and empty spots before changes", () => {
    const after = { ...BASE, changes: [swap("A", "B")], holes: [hole(null)] };
    expect(whatChanged(BASE, after).map((i) => i.key)[0]).toBe("empty:RB#0");
  });

  it("a change with a locked starter no longer holds", () => {
    const [item] = whatChanged(BASE, { ...BASE, changes: [swap("A", "B")] }) as [Item];
    const locked = { ...swap("A", "B"), start: { ...player("A"), locked: true } };
    expect(lineupItemHolds(item, { ...BASE, changes: [locked] })).toBe(false);
  });
});

describe("items that stop holding", () => {
  const [bijan] = whatChanged(BASE, { ...BASE, holes: [hole("Bijan Robinson")] }) as [Item];
  const [swapItem] = whatChanged(BASE, { ...BASE, changes: [swap("A", "B")] }) as [Item];

  it("a hole holds while it is there and his game has not started", () => {
    expect(lineupItemHolds(bijan, { ...BASE, holes: [hole("Bijan Robinson")] })).toBe(true);
    expect(lineupItemHolds(bijan, BASE)).toBe(false);
    const started = {
      ...hole("Bijan Robinson"),
      player: { ...player("Bijan Robinson", "Out"), locked: true },
    };
    expect(lineupItemHolds(bijan, { ...BASE, holes: [started] })).toBe(false);
  });

  it("a change holds while it is advised and neither player is locked", () => {
    expect(lineupItemHolds(swapItem, { ...BASE, changes: [swap("A", "B")] })).toBe(true);
    expect(lineupItemHolds(swapItem, BASE)).toBe(false);
    const locked = { ...swap("A", "B"), sit: { ...player("B"), locked: true } };
    expect(lineupItemHolds(swapItem, { ...BASE, changes: [locked] })).toBe(false);
  });

  it("a Waivers item holds while the status or first move does", () => {
    const advice = (injury: string | null, first: string) =>
      ({
        week: 16,
        roster: [{ playerId: "r1", name: "Roster Guy", injury }],
        moves: [{ add: { playerId: first, name: first } }],
      }) as unknown as WaiverAdvice;
    const [hurt, top] = whatChangedWaivers(advice(null, "x"), advice("Out", "y")) as [Item, Item];
    expect(waiverItemHolds(hurt, advice("Out", "x"))).toBe(true);
    expect(waiverItemHolds(hurt, advice(null, "x"))).toBe(false);
    expect(waiverItemHolds(top, advice("Out", "y"))).toBe(true);
    expect(waiverItemHolds(top, advice("Out", "x"))).toBe(false);
  });

  it("names the day when the earlier answer is from another day", () => {
    const night = Date.parse("2026-12-26T19:34:00");
    expect(sinceText(night, night + 60_000)).not.toMatch(/^[A-Z][a-z]{2} /);
    expect(sinceText(night, night + 24 * 3_600_000)).toMatch(/^Sat \d/);
  });
});

describe("whatChangedWaivers", () => {
  const advice = (injury: string | null, first: string): WaiverAdvice =>
    ({
      week: 16,
      roster: [{ playerId: "r1", name: "Roster Guy", injury }],
      moves: [{ add: { playerId: first, name: first } }],
    }) as unknown as WaiverAdvice;

  it("names a rostered player's new injury status and a different first move", () => {
    expect(texts(whatChangedWaivers(advice(null, "x"), advice("Out", "x")))).toEqual([
      "Roster Guy is now Out",
    ]);
    expect(texts(whatChangedWaivers(advice(null, "x"), advice(null, "y")))).toEqual([
      "the top pickup is now y",
    ]);
    expect(whatChangedWaivers(advice("Out", "x"), advice("Out", "x"))).toEqual([]);
  });

  it("says nothing when an injury cleared, a player is newly rostered, or the week differs", () => {
    expect(whatChangedWaivers(advice("Questionable", "x"), advice(null, "x"))).toEqual([]);
    const claimed = advice("Out", "x");
    const rosterBefore = { ...advice(null, "x"), roster: [] } as WaiverAdvice;
    expect(whatChangedWaivers(rosterBefore, claimed)).toEqual([]);
    expect(whatChangedWaivers(advice(null, "x"), { ...advice("Out", "y"), week: 17 })).toEqual([]);
  });

  it("does not announce two near-equal pickups swapping places", () => {
    const moves = (...ids: string[]) =>
      ({
        week: 16,
        roster: [],
        moves: ids.map((id) => ({ add: { playerId: id, name: id } })),
      }) as unknown as WaiverAdvice;
    expect(whatChangedWaivers(moves("a", "b", "c"), moves("b", "a", "c"))).toEqual([]);
    expect(texts(whatChangedWaivers(moves("a", "b", "c"), moves("d", "a", "b")))).toEqual([
      "the top pickup is now d",
    ]);
  });
});

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

function visibility(state: "visible" | "hidden"): void {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  document.dispatchEvent(new Event("visibilitychange"));
}

async function time(ms: number): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

describe("the line on an open Lineup page", () => {
  let body: LineupOut;
  let fetch: LeagueFetch;
  const props = () => ({
    serverUrl: "https://ontheclock.example",
    token: "league-token-0123456789",
    platform: "sleeper" as const,
    username: "me",
    now: () => Date.now(),
    fetch,
  });
  const out = { ...BASE, holes: [hole("Bijan Robinson")] };

  beforeEach(() => {
    vi.useFakeTimers({
      toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "Date"],
    });
    vi.setSystemTime(START);
    body = BASE;
    fetch = (url) => Promise.resolve(url.includes("/waivers") ? answer(404) : answer(200, body));
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    visibility("visible");
  });

  it("is a status region from the start, empty, and says nothing on the first load", async () => {
    body = out;
    render(<Lineup {...props()} leagueId="1180208371531350016" />);
    await time(0);
    expect(document.querySelector(".otl-whatsnew")?.textContent).toBe("");
  });

  it("says what is new after a timed re-read, with Show me and Dismiss", async () => {
    render(<Lineup {...props()} leagueId="1180208371531350016" />);
    await time(0);
    body = out;
    await time(5 * MIN + 100);
    expect(document.querySelector(".otl-whatsnew")?.textContent).toContain(
      `New since ${clockText(START)}: Bijan Robinson is Out.`,
    );
    fireEvent.click(screen.getByRole("button", { name: "Show me" }));
    expect(document.activeElement?.id).toBe("otl-lineup-holes");
    const dismiss = screen.getByRole("button", { name: "Dismiss" });
    dismiss.focus();
    fireEvent.click(dismiss);
    expect(document.querySelector(".otl-whatsnew")?.textContent).toBe("");
    // The button went with the line: the keyboard is on a heading, not at the top of the page.
    expect(document.activeElement?.tagName).toMatch(/^H[12]$/);
  });

  it("says the time of the answer it is new against, not the time now", async () => {
    render(<Lineup {...props()} leagueId="1180208371531350016" />);
    await time(0);
    body = out;
    await time(5 * MIN + 100);
    const text = document.querySelector(".otl-whatsnew")?.textContent ?? "";
    expect(text).toContain(`New since ${clockText(START)}`);
    expect(text).not.toContain(clockText(START + 5 * MIN + 100));
  });

  it("replaces an older line with a newer one, never stacks", async () => {
    render(<Lineup {...props()} leagueId="1180208371531350016" />);
    await time(0);
    body = out;
    await time(5 * MIN + 100);
    body = { ...out, holes: [hole("Bijan Robinson"), hole("Tyler Allgeier")] };
    await time(5 * MIN + 100);
    const text = document.querySelector(".otl-whatsnew")?.textContent ?? "";
    expect(text).toContain("Tyler Allgeier is Out");
    expect(text.match(/New since/g)).toHaveLength(1);
  });

  it("says nothing when only points moved, and clears on a league change", async () => {
    const view = render(<Lineup {...props()} leagueId="1180208371531350016" />);
    await time(0);
    body = { ...BASE, pointsSet: 90 };
    await time(5 * MIN + 100);
    expect(document.querySelector(".otl-whatsnew")?.textContent).toBe("");
    body = out;
    await time(5 * MIN + 100);
    expect(document.querySelector(".otl-whatsnew")?.textContent).toContain("New since");
    view.rerender(<Lineup {...props()} leagueId="999999" />);
    await time(0);
    expect(document.querySelector(".otl-whatsnew")?.textContent).toBe("");
  });

  const line = (): string => document.querySelector(".otl-whatsnew")?.textContent ?? "";

  it("drops the line when the starter is fixed on the site and nothing is new", async () => {
    render(<Lineup {...props()} leagueId="1180208371531350016" />);
    await time(0);
    body = out;
    await time(5 * MIN + 100);
    expect(line()).toContain("Bijan Robinson is Out");
    body = BASE; // benched on the league's site
    await time(5 * MIN + 100);
    expect(line()).toBe("");
  });

  it("drops one of two items that is gone, keeps the other, and does not read it again", async () => {
    render(<Lineup {...props()} leagueId="1180208371531350016" />);
    await time(0);
    body = { ...BASE, holes: [hole("Bijan Robinson"), hole("Tyler Allgeier")] };
    await time(5 * MIN + 100);
    const kept = [...document.querySelectorAll(".otl-whatsnew-bar p span")].find((el) =>
      el.textContent?.includes("Tyler Allgeier"),
    );
    expect(line()).toContain("Bijan Robinson is Out, Tyler Allgeier is Out");
    body = { ...BASE, holes: [hole("Tyler Allgeier")] };
    await time(5 * MIN + 100);
    expect(line()).toContain("Tyler Allgeier is Out");
    expect(line()).not.toContain("Bijan");
    // Same element: it was not removed and added again, so it is not announced again.
    expect([...document.querySelectorAll(".otl-whatsnew-bar p span")]).toContain(kept);
  });

  it("keeps an older item that is still true when a newer one comes and goes", async () => {
    render(<Lineup {...props()} leagueId="1180208371531350016" />);
    await time(0);
    body = { ...BASE, holes: [hole("Bijan Robinson")] };
    await time(5 * MIN + 100);
    body = { ...BASE, holes: [hole("Bijan Robinson"), hole("Tyler Allgeier")] };
    await time(5 * MIN + 100);
    expect(line()).toContain("Tyler Allgeier is Out, Bijan Robinson is Out");
    body = { ...BASE, holes: [hole("Bijan Robinson")] }; // Tyler fixed; Bijan is still out
    await time(5 * MIN + 100);
    expect(line()).toContain("Bijan Robinson is Out");
    expect(line()).not.toContain("Tyler");
  });

  it("keeps the older 'since' time for an item that stays, and the sort puts injuries first", async () => {
    render(<Lineup {...props()} leagueId="1180208371531350016" />);
    await time(0);
    body = { ...BASE, changes: [swap("A", "B")] };
    await time(5 * MIN + 100);
    const first = clockText(START);
    body = { ...BASE, changes: [swap("A", "B")], holes: [hole("Bijan Robinson")] };
    await time(5 * MIN + 100);
    expect(line()).toContain("Bijan Robinson is Out, start A, sit B");
    body = { ...BASE, changes: [swap("A", "B")] }; // Bijan fixed; the change remains
    await time(5 * MIN + 100);
    expect(line()).toContain(`New since ${first}: start A, sit B`);
  });

  it("keeps an older injury before a newer change to make", async () => {
    render(<Lineup {...props()} leagueId="1180208371531350016" />);
    await time(0);
    body = { ...BASE, holes: [hole("Bijan Robinson")] };
    await time(5 * MIN + 100);
    body = { ...body, changes: [swap("A", "B")] }; // new change; Bijan is still out
    await time(5 * MIN + 100);
    expect(line()).toMatch(/^New since .*?: Bijan Robinson is Out, start A, sit B/);
  });

  it("Show me goes to the change's own heading while Do now is on the page", async () => {
    body = { ...BASE, holes: [hole("Bijan Robinson")] }; // already out when the page opened
    render(<Lineup {...props()} leagueId="1180208371531350016" />);
    await time(0);
    body = { ...body, changes: [swap("A", "B")] };
    await time(5 * MIN + 100);
    expect(line()).toContain("start A, sit B");
    expect(line()).not.toContain("Bijan");
    fireEvent.click(screen.getByRole("button", { name: "Show me" }));
    expect(document.activeElement?.id).toBe("otl-lineup-changes");
  });

  it("drops an item whose game has started", async () => {
    render(<Lineup {...props()} leagueId="1180208371531350016" />);
    await time(0);
    body = out;
    await time(5 * MIN + 100);
    const started = {
      ...hole("Bijan Robinson"),
      player: { ...player("Bijan Robinson", "Out"), locked: true },
    };
    body = { ...BASE, holes: [started] };
    await time(5 * MIN + 100);
    expect(line()).toBe("");
  });

  it("Show me goes to a heading that is still on the page, never nowhere", async () => {
    render(<Lineup {...props()} leagueId="1180208371531350016" />);
    await time(0);
    body = { ...BASE, holes: [hole("Bijan Robinson")], changes: [swap("A", "B")] };
    await time(5 * MIN + 100);
    body = { ...BASE, changes: [swap("A", "B")] }; // Do now is gone; Changes to make stays
    await time(5 * MIN + 100);
    fireEvent.click(screen.getByRole("button", { name: "Show me" }));
    expect(document.activeElement?.id).toBe("otl-lineup-changes");
  });
});

describe("the line on an open Waivers page goes when the status clears", () => {
  const TOKEN = "league-token-0123456789";
  const LEAGUE = "1180208371531350016";
  const advice = (injury: string | null) => ({
    week: 16,
    roster: [
      {
        playerId: "r1",
        name: "Roster Guy",
        injury,
        position: "WR",
        team: "KC",
        perGame: 9,
        projected: 9,
        averaged: false,
        counted: null,
        statusChanged: false,
        updatedAt: null,
      },
    ],
    moves: [],
    starters: [],
    trending: [],
    alerts: [],
    streams: [],
    newsWindow: null,
    refreshSeconds: null,
    projectionsAt: new Date(START).toISOString(),
    budgetLeft: null,
    irReturns: [],
    lockHold: false,
  });

  function store(platform: "sleeper" | "espn") {
    const data = new Map<string, string>();
    const storage = {
      getItem: (k: string) => data.get(k) ?? null,
      setItem: (k: string, v: string) => void data.set(k, v),
    };
    storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    storage.setItem(
      "ontheclock.league.v1",
      JSON.stringify({ leagueId: LEAGUE, username: "me", name: "T" }),
    );
    savePlatform(storage, platform);
    return storage;
  }

  beforeEach(() => {
    vi.useFakeTimers({
      toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "Date"],
    });
    vi.setSystemTime(START);
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  for (const platform of ["sleeper", "espn"] as const) {
    it(`${platform}: a new status shows the line, and it goes when the status clears`, async () => {
      let injury: string | null = null;
      const fetch: LeagueFetch = (url) => {
        if (url.endsWith("/api/v1/espn/leagues")) {
          return Promise.resolve(
            answer(200, [
              { leagueId: "555111", season: 2026, readAt: new Date(START).toISOString() },
            ]),
          );
        }
        return Promise.resolve(answer(200, advice(injury)));
      };
      render(
        <LeagueApp
          serverUrl="https://x.test"
          storage={store(platform)}
          fetch={fetch}
          now={() => Date.now()}
          tabHistory={startOn("waivers")}
        />,
      );
      await time(0);
      await time(0);
      await time(0);
      injury = "Out";
      await time(5 * MIN + 100);
      expect(document.querySelector(".otl-whatsnew")?.textContent).toContain(
        "Roster Guy is now Out",
      );
      injury = null; // cleared on the site
      await time(5 * MIN + 100);
      expect(document.querySelector(".otl-whatsnew")?.textContent).toBe("");
    });
  }
});
