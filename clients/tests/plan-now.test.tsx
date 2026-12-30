/** The plan on draft night (#2712). Every league, team and player is made up. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { BoardFetch } from "../src/board/load";
import { nowRound, planNow } from "../src/board/plan/now";
import { foldedLine, PlanNow } from "../src/board/plan/PlanNow";
import type { DraftSnapshot, PlanRound } from "../src/core/api.gen";

afterEach(cleanup);

const who = (n: number) => ({
  playerId: `sleeper:${String(n)}`,
  name: `Player ${String(n)}`,
  position: "RB",
  team: "KC",
});
const ROUNDS: PlanRound[] = [
  { round: 2, players: [who(1), who(2), who(3)], note: "a back" },
  { round: 3, players: [who(4)], note: "" },
  { round: 5, players: [who(5)], note: "" },
];
const entry = (n: number, pickNo: number | null, isKeeper = false) => ({
  player: { playerKey: `sleeper:${String(n)}` },
  pickNo,
  isKeeper,
});
const snapshot = (picksMade: number, mine: unknown[], theirs: unknown[]): DraftSnapshot =>
  ({
    picksMade,
    status: "drafting",
    context: {
      leagueId: "77",
      platform: "sleeper",
      settings: { teams: 4, draftType: "snake" },
      slotToManagerId: { "1": "a", "2": "b" },
    },
    teams: [
      { managerId: "a", entries: mine },
      { managerId: "b", entries: theirs },
    ],
  }) as unknown as DraftSnapshot;
const NAMES = [
  { slot: 1, name: "You FC" },
  { slot: 2, name: "Rivals" },
];

describe("this round of the plan", () => {
  it("is the one on the clock, or the next once you have picked in it", () => {
    expect(nowRound(snapshot(4, [], []), 1)).toBe(2);
    expect(nowRound(snapshot(5, [entry(9, 5)], []), 1)).toBe(3);
    // A keeper is no pick of yours in the round.
    expect(nowRound(snapshot(4, [entry(9, 5, true)], []), 1)).toBe(2);
  });

  it("strikes who is taken, says by whom and marks the first still free", () => {
    const rows = planNow(ROUNDS, snapshot(4, [entry(2, 1)], [entry(1, 2)]), 1, NAMES);
    expect(rows.map((r) => r.round)).toEqual([2, 3]);
    expect(rows[0]!.players.map((p) => [p.takenBy, p.next])).toEqual([
      ["Rivals", false],
      ["you", false],
      [null, true],
    ]);
  });

  it("marks none when all are gone", () => {
    const all = [entry(1, 1), entry(2, 2), entry(3, 3)];
    const rows = planNow(ROUNDS, snapshot(4, [], all), 1, NAMES);
    expect(rows[0]!.players.some((p) => p.next)).toBe(false);
  });
});

describe("the card", () => {
  it("shows your plan, reads it once, folds and remembers", async () => {
    let reads = 0;
    const fetch: BoardFetch = () => {
      reads += 1;
      return Promise.resolve({
        status: 200,
        json: () => Promise.resolve({ rounds: ROUNDS, updatedAt: "t" }),
      });
    };
    const kept = new Map<string, string>();
    const storage = {
      getItem: (k: string) => kept.get(k) ?? null,
      setItem: (k: string, v: string) => void kept.set(k, v),
      removeItem: (k: string) => void kept.delete(k),
    };
    const card = (made: number) => (
      <PlanNow
        server={{ fetch: (...a) => fetch(...a), serverUrl: "https://x.test", token: "k" }}
        storage={storage}
        snapshot={snapshot(made, [], [entry(1, 2)])}
        slot={1}
        teams={NAMES}
      />
    );
    const drawn = render(card(4));
    const fold = await screen.findByRole("button", { name: "Your plan for this round" });
    drawn.rerender(card(5));
    expect(screen.getByText(/taken by Rivals/)).toBeTruthy();
    expect(reads).toBe(1);
    fireEvent.click(fold);
    expect(screen.queryByText("Round 2")).toBeNull();
    expect(kept.get("ot:plan-folded")).toBe("1");
  });
});

describe("on a short screen (#3216)", () => {
  afterEach(() => vi.unstubAllGlobals());
  const short = () => vi.stubGlobal("matchMedia", () => ({ matches: true }));
  const show = (rounds: PlanRound[], theirs: unknown[]) =>
    render(
      <PlanNow
        server={{
          fetch: () =>
            Promise.resolve({
              status: 200,
              json: () => Promise.resolve({ rounds, updatedAt: "t" }),
            }),
          serverUrl: "https://x.test",
          token: "k",
        }}
        storage={{ getItem: () => null, setItem: () => undefined }}
        snapshot={snapshot(4, [], theirs)}
        slot={1}
        teams={NAMES}
      />,
    );

  it("starts folded to who is next", async () => {
    short();
    show(ROUNDS, [entry(1, 1)]);
    const line = await screen.findByRole("button", { name: "Your plan: Player 2 next" });
    expect(line.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByText("Round 2")).toBeNull();
  });

  it("says when all are gone", async () => {
    short();
    const all = [1, 2, 3, 4].map((n) => entry(n, n));
    show(ROUNDS, all);
    expect(await screen.findByRole("button", { name: "Your plan: all taken" })).toBeTruthy();
  });

  it("keeps its plain name for a round with only a note", () => {
    expect(foldedLine([{ round: 2, note: "a back", players: [] }])).toBe(
      "Your plan for this round",
    );
  });
});
