/** The hand-off sheet on the Lineup and Waivers tabs (issue #2003): the moves, the button
 * to Sleeper, and the reads on coming back. Made-up league and players. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut, LineupSeatOut } from "../src/core/api.gen";
import { loadHandOff } from "../src/league/hand-off";
import { Lineup } from "../src/league/Lineup";

const LEAGUE = "1180208371531350016";
const OTHER = "1180208371531350099";
const NOW = Date.parse("2026-12-27T15:00:00Z");

const p = (name: string): LineupPlayerOut => ({
  playerId: name,
  name,
  position: "WR",
  team: "KC",
  injury: null,
  projected: 10,
  counted: null,
  low: 3,
  high: 18,
  kickoff: "2026-12-27T18:00:00Z",
});

const swap = (start: string, sit: string) => ({
  start: p(start),
  sit: p(sit),
  pointsChange: 4,
  oddsChange: 0.03,
  moves: [],
});

/** A lineup with these two set, and the changes still advised from there. */
function lineup(set: readonly string[], changes: LineupOut["changes"]): LineupOut {
  const seats: LineupSeatOut[] = set.map((name) => ({ slot: "WR", player: p(name) }));
  return {
    week: 16,
    team: "Little Lambs",
    opponent: "Rams",
    noOdds: null,
    notes: [],
    startersKnown: true,
    fine: changes.length === 0,
    oddsSet: 0.31,
    oddsBest: 0.42,
    oddsIfTheyFix: null,
    pointsSet: 96.4,
    pointsBest: 110.2,
    weeklySource: "sleeper",
    opponentPoints: 118.6,
    holes: [],
    changes,
    upside: null,
    closeCalls: [],
    best: seats,
    ...(changes.length === 0 ? {} : { setSeats: seats }),
    projectionsAt: "2026-12-27T12:00:00Z",
  };
}

const BOTH = lineup(
  ["Old One", "Old Two"],
  [swap("New One", "Old One"), swap("New Two", "Old Two")],
);
const HALF = lineup(["New One", "Old Two"], [swap("New Two", "Old Two")]);
const DONE = lineup(["New One", "New Two"], []);

let state: DocumentVisibilityState = "visible";
let answer: LineupOut = BOTH;
let asked: string[] = [];

const fetcher = (url: string) => {
  const lineups = /\/lineup(\?|$)/.test(url);
  if (lineups) asked.push(url);
  const body = lineups ? answer : {};
  return Promise.resolve({
    status: lineups ? 200 : 404,
    json: () => Promise.resolve(body),
  });
};

function tab(leagueId = LEAGUE, platform: "sleeper" | "espn" = "sleeper") {
  return (
    <Lineup
      serverUrl="https://ontheclock.example"
      fetch={fetcher}
      token="league-token-0123456789"
      platform={platform}
      leagueId={leagueId}
      username="made_up"
      now={() => Date.now()}
    />
  );
}

const wait = (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
const see = async (next: DocumentVisibilityState) => {
  state = next;
  void act(() => void document.dispatchEvent(new Event("visibilitychange")));
  await wait(0);
};
const said = () => document.querySelector(".otl-hand-words")?.textContent;
const fresh = () => asked.filter((url) => url.includes("refresh=true")).length;
const ticks = () =>
  [...document.querySelectorAll(".otl-hand-lines li")].map((li) => li.getAttribute("data-state"));

async function open(site = "Sleeper"): Promise<void> {
  await wait(0);
  fireEvent.click(screen.getByRole("button", { name: `Set it on ${site}` }));
  await wait(0);
}

beforeAll(async () => {
  await loadHandOff();
});
beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(NOW);
  state = "visible";
  answer = BOTH;
  asked = [];
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("the hand-off to Sleeper", () => {
  it("lists the moves with one button to the league, and asks nothing new yet", async () => {
    render(tab());
    await open();
    expect(screen.getByRole("heading", { name: "Set it on Sleeper" })).not.toBeNull();
    expect(document.querySelectorAll(".otl-hand-lines li")).toHaveLength(2);
    expect(document.querySelector(".otl-hand-lines")?.textContent).toContain(
      "Tap WR, choose New One",
    );
    const link = screen.getByRole("link", { name: "Open Sleeper" });
    expect(link.getAttribute("href")).toBe(`https://sleeper.com/leagues/${LEAGUE}/team`);
    expect(said()).toBe("");
    expect(asked).toHaveLength(1);
  });

  it("copies the moves", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    render(tab());
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Copy the moves" }));
    expect(writeText).toHaveBeenCalledWith("1. Tap WR, choose New One\n2. Tap WR, choose New Two");
  });

  it("ticks each swap as it is seen, one after the other", async () => {
    render(tab());
    await open();
    await see("hidden");
    answer = HALF;
    await see("visible");
    expect(ticks()).toEqual(["done", "todo"]);
    expect(said()).toBe("1 left: Tap WR, choose New Two.");
    await see("hidden");
    answer = DONE;
    await see("visible");
    expect(ticks()).toEqual(["done", "done"]);
    expect(said()).toBe("All set. Your lineup matches the advice.");
    expect(screen.queryByRole("button", { name: "Check again" })).toBeNull();
  });

  it("is ticked within 15 seconds when Sleeper is slow to say so", async () => {
    render(tab());
    await open();
    await see("hidden");
    await see("visible");
    expect(said()).toBe("Checking your lineup…");
    await wait(10_000);
    answer = DONE;
    await wait(5000);
    expect(said()).toBe("All set. Your lineup matches the advice.");
  });

  it("reads fresh at most four times a return, then says no change shows", async () => {
    render(tab());
    await open();
    await see("hidden");
    await see("visible");
    await wait(30_000);
    expect(fresh()).toBe(4);
    expect(said()).toBe("Sleeper doesn't show a change yet.");
    await wait(20_000);
    expect(fresh()).toBe(4);
    answer = DONE;
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await wait(0);
    expect(fresh()).toBe(5);
    expect(ticks()).toEqual(["done", "done"]);
  });

  it("reads nothing while the page is hidden", async () => {
    render(tab());
    await open();
    await see("hidden");
    await see("visible");
    await see("hidden");
    const before = asked.length;
    await wait(60_000);
    expect(asked).toHaveLength(before);
  });

  it("shuts for another league, which is read as usual", async () => {
    const page = render(tab());
    await open();
    await see("hidden");
    page.rerender(tab(OTHER));
    await wait(0);
    expect(document.querySelector(".otl-hand")).toBeNull();
    expect(asked.at(-1)).toContain(OTHER);
    expect(asked.at(-1)).not.toContain("refresh");
  });

  it("looks once on ESPN and waits for the next read", async () => {
    render(tab(LEAGUE, "espn"));
    await open("ESPN");
    await see("hidden");
    const before = asked.length;
    await see("visible");
    await wait(30_000);
    expect(asked.length - before).toBeLessThanOrEqual(1);
    expect(fresh()).toBe(0);
    expect(said()).toBe("Checked at the next read.");
  });
});
