/** Saying what is new when an open Lineup page's answer is replaced (issue #1015). */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut, LineupSwapOut, WaiverAdvice } from "../src/core/api.gen";
import { clockText } from "../src/league/keep-current";
import { Lineup } from "../src/league/Lineup";
import type { LeagueFetch } from "../src/league/load";
import { listItems, whatChanged, whatChangedWaivers } from "../src/league/what-changed";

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
    scored: null,
    counted: null,
    kickoff: null,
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
  survive: null,
  live: null,
  rainPending: false,
};

describe("whatChanged", () => {
  it("names a starter newly ruled out, and the Fix first card is where Show me goes", () => {
    const found = whatChanged(BASE, { ...BASE, holes: [hole("Bijan Robinson")] });
    expect(found).toEqual({ items: ["Bijan Robinson is Out"], target: "otl-lineup-holes" });
  });

  it("names a new empty spot", () => {
    expect(whatChanged(BASE, { ...BASE, holes: [hole(null)] })?.items).toEqual(["RB is empty"]);
  });

  it("names a new change to make, and points to Changes to make", () => {
    const found = whatChanged(BASE, { ...BASE, changes: [swap("Denzel Boston", "Devaughn Vele")] });
    expect(found).toEqual({
      items: ["start Denzel Boston, sit Devaughn Vele"],
      target: "otl-lineup-changes",
    });
  });

  it("says nothing when only points or odds moved", () => {
    expect(whatChanged(BASE, { ...BASE, pointsSet: 90, oddsSet: 0.3, oddsBest: 0.4 })).toBeNull();
  });

  it("says nothing when a hole went away, or one that was there stays", () => {
    const had = { ...BASE, holes: [hole("Bijan Robinson")], changes: [swap("A", "B")] };
    expect(whatChanged(had, BASE)).toBeNull();
    expect(whatChanged(had, { ...had, pointsSet: 80 })).toBeNull();
  });

  it("says nothing for another week or team", () => {
    const out = { ...BASE, holes: [hole("Bijan Robinson")] };
    expect(whatChanged(BASE, { ...out, week: 17 })).toBeNull();
    expect(whatChanged(BASE, { ...out, team: "Other" })).toBeNull();
  });

  it("names injuries first, two at most, then 'and 1 more'", () => {
    const after = {
      ...BASE,
      holes: [hole("Bijan Robinson")],
      changes: [swap("A", "B"), swap("C", "D")],
    };
    const found = whatChanged(BASE, after);
    expect(found?.items).toHaveLength(3);
    expect(found?.items[0]).toBe("Bijan Robinson is Out");
    expect(listItems(found?.items ?? [])).toBe("Bijan Robinson is Out, start A, sit B and 1 more");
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
    expect(whatChangedWaivers(advice(null, "x"), advice("Out", "x"))?.items).toEqual([
      "Roster Guy is now Out",
    ]);
    expect(whatChangedWaivers(advice(null, "x"), advice(null, "y"))?.items).toEqual([
      "the top pickup is now y",
    ]);
    expect(whatChangedWaivers(advice("Out", "x"), advice("Out", "x"))).toBeNull();
  });

  it("says nothing when an injury cleared, a player is newly rostered, or the week differs", () => {
    expect(whatChangedWaivers(advice("Questionable", "x"), advice(null, "x"))).toBeNull();
    const claimed = advice("Out", "x");
    const rosterBefore = { ...advice(null, "x"), roster: [] } as WaiverAdvice;
    expect(whatChangedWaivers(rosterBefore, claimed)).toBeNull();
    expect(whatChangedWaivers(advice(null, "x"), { ...advice("Out", "y"), week: 17 })).toBeNull();
  });

  it("does not announce two near-equal pickups swapping places", () => {
    const moves = (...ids: string[]) =>
      ({
        week: 16,
        roster: [],
        moves: ids.map((id) => ({ add: { playerId: id, name: id } })),
      }) as unknown as WaiverAdvice;
    expect(whatChangedWaivers(moves("a", "b", "c"), moves("b", "a", "c"))).toBeNull();
    expect(whatChangedWaivers(moves("a", "b", "c"), moves("d", "a", "b"))?.items).toEqual([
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
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(document.querySelector(".otl-whatsnew")?.textContent).toBe("");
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
});
