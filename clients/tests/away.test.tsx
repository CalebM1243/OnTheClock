/** "Can't make your draft": the list to type into ESPN or Sleeper. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { BoardPlayer, PlanRound } from "../src/core/api.gen";
import type { PlayerTag } from "../src/core/tags";
import { AwayApp, notFor } from "../src/away/AwayApp";
import {
  entries,
  espnPosition,
  listText,
  loadTicks,
  roundPosition,
  saveTicks,
} from "../src/away/model";
import { whenWords } from "../src/away/Yours";
import { DEFAULT_SETUP, saveSetup, type LeagueSetup } from "../src/site/league-setup";
import { rememberFacts } from "../src/site/ready";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const NOW = Date.parse("2027-08-20T12:00:00Z");
const DRAFT = Date.parse("2027-08-29T23:00:00Z");

const player = (id: string, name: string, position: string, adp: number, valueRank: number) =>
  ({
    playerId: `sleeper:${id}`,
    name,
    position,
    team: "BUF",
    adp,
    valueRank,
    bye: null,
  }) as unknown as BoardPlayer;
const BOARD = [
  player("1", "Ann Runner", "RB", 3, 3),
  player("2", "Bo Catcher", "WR", 8, 2),
  player("3", "Cy Kicker", "K", 150, 4),
  player("4", "Di Passer", "QB", 40, 1),
  player("5", "Ed Defense", "DEF", 140, 5),
];
const rounds: PlanRound[] = [
  { round: 2, players: [{ playerId: "sleeper:2", name: "Bo Catcher", position: "WR", team: "X" }] },
  {
    round: 1,
    players: [
      { playerId: "sleeper:3", name: "Cy Kicker", position: "K", team: "X" },
      { playerId: "sleeper:1", name: "Ann Runner", position: "RB", team: "X" },
    ],
  },
] as unknown as PlanRound[];
const tag = (id: string, place?: number): [string, PlayerTag] => [
  `sleeper:${id}`,
  { playerId: `sleeper:${id}`, tag: "target", note: "", ...(place === undefined ? {} : { place }) },
];
const tags = new Map([tag("5"), tag("4", 0), tag("1", 1), tag("9")]);

describe("the order of the list", () => {
  it("is the plan by round, then My list, nobody twice, kickers and defenses last", () => {
    const { entries: list, unknown } = entries(rounds, tags, BOARD);
    expect(list.map((e) => e.name)).toEqual([
      "Ann Runner",
      "Bo Catcher",
      "Di Passer",
      "Cy Kicker",
      "Ed Defense",
    ]);
    expect(unknown).toBe(1);
    expect(listText(list.slice(0, 1))).toBe("1. Ann Runner, RB, X");
  });

  it("gives ESPN a round's position only where the plan's players share one", () => {
    expect(roundPosition(rounds[0] as PlanRound)).toBe("WR");
    expect(roundPosition(rounds[1] as PlanRound)).toBeNull();
    expect(roundPosition({ round: 3, players: [] } as unknown as PlanRound)).toBeNull();
    expect(espnPosition("DEF")).toBe("D/ST");
  });
});

function memory() {
  const kept = new Map<string, string>();
  return {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
    removeItem: (key: string) => void kept.delete(key),
  };
}

it("keeps ticks for one league and season", () => {
  const store = memory();
  saveTicks(store, "espn:1", 2027, new Set(["1", "2"]));
  expect([...loadTicks(store, "espn:1", 2027)]).toEqual(["1", "2"]);
  expect(loadTicks(store, "espn:2", 2027).size).toBe(0);
  expect(loadTicks(store, "espn:1", 2028).size).toBe(0);
});

describe("until when", () => {
  it("closes ESPN an hour before, across the clocks changing", () => {
    // The clocks go back in Chicago on 7 Nov 2027 at 2:00: an hour before 2:30 is 1:30.
    const late = Date.parse("2027-11-07T08:30:00Z");
    expect(whenWords("espn", late, NOW, "America/Chicago").until).toBe(
      "ESPN takes changes until Sun, Nov 7, 1:30 AM CST.",
    );
    expect(whenWords("espn", DRAFT, DRAFT - 60, "America/Chicago").until).toContain(
      "stopped taking changes",
    );
    expect(whenWords("sleeper", DRAFT, NOW, "America/Chicago").until).toContain("until the draft");
    expect(whenWords("sleeper", null, NOW).draft).toContain("don't know");
  });

  it("is not for an auction, a dynasty league or a draft that is over", () => {
    const setup: LeagueSetup = { ...DEFAULT_SETUP, source: { kind: "espn", id: "1" } };
    const facts = { dateMs: DRAFT, readAt: NOW, drafted: false };
    expect(notFor(setup, facts, false, NOW)).toBe("");
    expect(notFor({ ...setup, auction: true }, facts, false, NOW)).toContain("auction");
    expect(notFor(setup, facts, true, NOW)).toContain("redraft");
    expect(notFor(setup, { ...facts, drafted: true }, false, NOW)).toContain("over");
    expect(notFor(setup, facts, false, DRAFT + 2 * 86_400_000)).toContain("over");
    expect(notFor(DEFAULT_SETUP, undefined, false, NOW)).toContain("Choose your league");
  });
});

/** The page with a plan and a list from the server. */
function show(site: "espn" | "sleeper", plan: readonly PlanRound[] = rounds, listed = tags) {
  const storage = memory();
  storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "k".repeat(24), slots: {} }));
  saveSetup(storage, { ...DEFAULT_SETUP, source: { kind: site, id: "123" }, slot: 5 });
  rememberFacts(storage, `${site}:123`, { dateMs: DRAFT, readAt: NOW, drafted: false });
  const fetch = vi.fn((url: string) => {
    const body = url.includes("/plans/")
      ? { rounds: plan }
      : url.includes("/board?")
        ? { players: BOARD, historyDays: 1, teams: 12 }
        : {};
    return Promise.resolve({ status: 200, ok: true, json: () => Promise.resolve(body) });
  });
  render(
    <AwayApp
      serverUrl=""
      storage={storage}
      fetch={fetch}
      loadTags={() => Promise.resolve([...listed.values()])}
      now={() => NOW}
    />,
  );
  return storage;
}

describe("the page", () => {
  it("lists an ESPN league's players with a box each, its rounds and what it does alone", async () => {
    const storage = show("espn");
    await screen.findByText("0 of 5 entered");
    expect(screen.getByRole("heading", { name: "Your rankings" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Rounds and limits" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "If you set nothing" })).toBeTruthy();
    const gone = screen.getByText(/usually gone before your pick 5/);
    expect(gone.closest("li")?.textContent).toContain("RB");
    expect(gone.closest("li")?.querySelector(".op-pic")).not.toBeNull();
    fireEvent.click(screen.getAllByRole("checkbox")[0] as HTMLElement);
    expect(screen.getByText("1 of 5 entered")).toBeTruthy();
    expect([...loadTicks(storage, "espn:123", 2027)]).toEqual(["1"]);
    expect(screen.getByRole("link", { name: "Open ESPN" }).getAttribute("href")).toContain("123");
  });

  it("is a queue for Sleeper, with no rounds to choose", async () => {
    show("sleeper");
    await screen.findByRole("heading", { name: "Your queue" });
    expect(screen.queryByRole("heading", { name: "Rounds and limits" })).toBeNull();
    expect(screen.getByRole("button", { name: "Copy the list" })).toBeTruthy();
  });

  it("says what it needs where there is neither plan nor list", async () => {
    show("sleeper", [], new Map());
    const board = await screen.findByRole("link", { name: "Open the Board" });
    expect(board.getAttribute("data-kind")).toBe("primary");
    expect(screen.getByRole("heading", { name: "Your list is empty" })).toBeTruthy();
  });

  it("says when the list can't be read", async () => {
    const storage = memory();
    storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "k".repeat(24) }));
    saveSetup(storage, { ...DEFAULT_SETUP, source: { kind: "espn", id: "1" } });
    render(
      <AwayApp
        serverUrl=""
        storage={storage}
        fetch={() => Promise.resolve({ status: 500, json: () => Promise.resolve({}) })}
        loadTags={() => Promise.resolve(null)}
      />,
    );
    await waitFor(() => expect(screen.getByRole("button", { name: /again/i })).toBeTruthy());
  });
});
