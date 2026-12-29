/** "Lately" on Trades and pickups (issue #2045). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { ActivityOut, CardPlayerOut } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { dayHeading, Lately } from "../src/league/Lately";
import type { LeagueFetch, Platform } from "../src/league/load";
import { PlayerOpener } from "../src/player/Tap";

process.env.TZ = "America/Chicago";
afterEach(cleanup);

// 10 at night on Sunday, December 27, in Chicago: already the 28th in UTC.
const NOW = Date.parse("2026-12-28T04:00:00Z");

const player = (id: string): CardPlayerOut => ({
  playerId: id,
  name: `P ${id}`,
  position: "RB",
  team: "KC",
});

const side = (team: number, gets: string[] = [], gives: string[] = []) => ({
  team,
  gets: gets.map(player),
  gives: gives.map(player),
  picks: [],
  money: 0,
});

const move = (at: string | null, over: Partial<ActivityOut> = {}): ActivityOut => ({
  kind: "free_agent",
  week: 16,
  at,
  paid: null,
  sides: [side(1, ["a"], ["b"])],
  ...over,
});

const NAMES = { "1": "Little Lambs", "2": "Big Cats" };

function store(): TextStore {
  const kept = new Map<string, string>();
  return {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => void kept.set(key, value),
  };
}

const serve =
  (moves: ActivityOut[], status = 200): LeagueFetch =>
  () =>
    Promise.resolve({ status, json: () => Promise.resolve({ moves }) });

function show(
  fetch: LeagueFetch,
  platform: Platform = "sleeper",
  storage = store(),
  names: Record<string, string> = NAMES,
) {
  return render(
    <PlayerOpener serverUrl="https://x.test" fetch={fetch as never} token="t" platform={platform}>
      <Lately
        serverUrl="https://x.test"
        fetch={fetch}
        token="league-token-0123456789"
        platform={platform}
        leagueId="1"
        names={names}
        storage={storage}
        now={() => NOW}
      />
    </PlayerOpener>,
  );
}

const rows = (container: Element): string[] =>
  [...container.querySelectorAll(".otl-move")].map((li) => li.textContent ?? "");

describe("the day of a move", () => {
  it("is the reader's own day, around midnight too", () => {
    const at = (iso: string) => dayHeading(move(iso), NOW);
    expect(at("2026-12-27T06:00:00Z")).toBe("Today"); // midnight in Chicago
    expect(at("2026-12-27T05:59:00Z")).toBe("Yesterday");
    expect(at("2026-12-22T18:00:00Z")).toBe("Tuesday, December 22");
    expect(dayHeading(move(null, { week: 9 }), NOW)).toBe("Week 9");
  });
});

describe("Lately", () => {
  it("says who was added and dropped, what it cost, and by whom", async () => {
    const view = show(
      serve([
        move("2026-12-27T15:00:00Z", { kind: "claim", paid: 12 }),
        move("2026-12-27T14:00:00Z", { kind: "drop", sides: [side(2, [], ["c"])] }),
        move("2026-12-26T14:00:00Z", { kind: "commissioner", sides: [side(2, ["d", "e"])] }),
      ]),
    );
    await screen.findByText("Today");
    const [claim, drop, byHand] = rows(view.container);
    expect(claim).toContain("Little Lambs");
    expect(claim).toContain("Added P a");
    expect(claim).toContain("Dropped P b");
    expect(claim).toContain("paid $12");
    expect(drop).toContain("Big CatsDropped P c");
    expect(drop).not.toContain("Added");
    expect(byHand).toContain("Added P d");
    expect(byHand).toContain("Added P e");
    expect(byHand).toContain("by the commissioner");
    expect(screen.getByText("Yesterday")).toBeTruthy();
    // Each player opens his view.
    expect(screen.getByRole("button", { name: "P c, player details" })).toBeTruthy();
  });

  it("puts both sides of a trade in one row, with picks and money", async () => {
    const trade = move("2026-12-27T15:00:00Z", {
      kind: "trade",
      sides: [
        side(1, ["a"], ["b"]),
        side(2, ["b"], ["a"]),
        { ...side(3), money: 15, picks: [{ season: "2027", round: 2, fromTeam: 1 }] },
      ],
    });
    const view = show(serve([trade]));
    await screen.findByText("Today");
    const [only, ...more] = rows(view.container);
    expect(more).toEqual([]);
    expect(only).toContain("Little LambsGotP a");
    expect(only).toContain("Big CatsGotP b");
    expect(only).toContain("Team 3Got2027 2nd-round pick (Little Lambs's)$15");
    expect(only).not.toContain("won");
  });

  it("narrows to trades, adds or drops", async () => {
    const view = show(serve([move("2026-12-27T15:00:00Z", { sides: [side(1, ["a"])] })]));
    await screen.findByText("Today");
    fireEvent.click(screen.getByRole("button", { name: /^Dropped/ }));
    expect(screen.getByText("Nobody was dropped lately.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^Trades/ }));
    expect(screen.getByText("No trades lately.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^Added/ }));
    expect(rows(view.container)).toHaveLength(1);
  });

  it("shows every player's picture, the counts and your own move", async () => {
    const names = { "1": "Little Lambs (you)", "2": "Big Cats" };
    const view = show(
      serve([
        move("2026-12-27T15:00:00Z", { kind: "trade", sides: [side(1, ["a"]), side(2)] }),
        move("2026-12-27T14:00:00Z", { sides: [side(2, ["c"], ["d"])] }),
      ]),
      "sleeper",
      store(),
      names,
    );
    await screen.findByText("Today");
    expect(view.container.querySelectorAll(".otl-mv-player .ot-tap")).toHaveLength(3);
    const [trade, pickup] = [...view.container.querySelectorAll<HTMLElement>(".otl-move")];
    expect(trade?.dataset["kind"]).toBe("trade");
    expect(trade?.textContent).toContain("Got nothing");
    expect(trade?.dataset["mine"]).toBe("");
    expect(pickup?.dataset["mine"]).toBeUndefined();
    expect(screen.getByRole("button", { name: "All 2" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Trades 1" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Dropped 1" })).toBeTruthy();
  });

  it("reads across the days, and takes Show all on from the right move", async () => {
    const moves = Array.from({ length: 8 }, (_, i) =>
      move(`2026-12-${i < 3 ? 27 : 26}T1${9 - i}:00:00Z`, { sides: [side(1, [`p${i}`])] }),
    );
    const view = show(serve(moves));
    await screen.findByText("Today");
    expect(view.container.querySelectorAll(".otl-lately-list")).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "Show all 8 moves" }));
    expect(rows(view.container).map((r) => /P p\d/.exec(r)?.[0])).toEqual(
      moves.map((_, i) => `P p${i}`),
    );
    expect(document.activeElement?.textContent).toContain("P p5");
  });

  it("shows the newest 5 until asked for all", async () => {
    const moves = Array.from({ length: 9 }, (_, i) =>
      move(`2026-12-27T1${i}:00:00Z`, { sides: [side(1, [`p${i}`])] }),
    );
    const view = show(serve(moves));
    await screen.findByText("Today");
    expect(rows(view.container)).toHaveLength(5);
    fireEvent.click(screen.getByRole("button", { name: "Show all 9 moves" }));
    expect(rows(view.container)).toHaveLength(9);
    expect(screen.getByRole("button", { name: "Show the newest 5 moves" })).toBeTruthy();
  });

  it("marks what is new since the last visit on this device", async () => {
    const storage = store();
    const first = move("2026-12-26T15:00:00Z");
    const one = show(serve([first]), "sleeper", storage);
    await screen.findByText("Yesterday");
    expect(one.container.querySelector(".otl-new")).toBeNull();
    one.unmount();
    const later = move("2026-12-27T15:00:00Z", { sides: [side(2, ["z"])] });
    const two = show(serve([later, first]), "sleeper", storage);
    await screen.findByText("Today");
    const [added, old] = rows(two.container);
    expect(added).toContain("Big Cats new");
    expect(old).not.toContain(" new");
  });

  it("lists ESPN's moves by week, and says why", async () => {
    show(serve([move(null)]), "espn");
    await screen.findByText("Week 16");
    expect(screen.getByText(/ESPN gives no times for moves/)).toBeTruthy();
  });

  it("says so when there is no move", async () => {
    show(serve([]));
    expect(await screen.findByText("No adds, drops or trades yet.")).toBeTruthy();
  });

  it("offers another try when the read fails", async () => {
    show(serve([], 500));
    expect(await screen.findByRole("button", { name: /try again/i })).toBeTruthy();
  });

  it("stays away before week 1 and on Yahoo", async () => {
    const early = { detail: "no week has been played yet" };
    const view = show(() => Promise.resolve({ status: 409, json: () => Promise.resolve(early) }));
    await new Promise((done) => setTimeout(done, 20));
    expect(view.container.querySelector(".otl-lately")).toBeNull();
    cleanup();
    expect(show(serve([]), "yahoo").container.querySelector(".otl-lately")).toBeNull();
  });
});
