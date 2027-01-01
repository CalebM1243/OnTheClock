/** The board's open squares: likely picks before the person's turn, their plan in their own. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AvailabilityReport, DraftSnapshot, LikelyPick, PlanRound } from "../src/core/api.gen";
import { LiveGrid } from "../src/dashboard/LiveGrid";
import { LIKELY_KEY } from "../src/dashboard/LikelyPicks";
import { openSquares } from "../src/dashboard/open-squares";

afterEach(cleanup);

const likely = (
  id: string,
  name: string,
  position: "RB" | "WR",
  probability: number,
): LikelyPick => ({ playerId: id, name, position, nflTeam: null, probability });

/** Four teams, a snake of three rounds, one pick made: the person has spot 4. */
function draft(over: Partial<DraftSnapshot> = {}): DraftSnapshot {
  const managers = [1, 2, 3, 4].map((n) => ({
    platformId: `m${n}`,
    displayName: `Manager ${n}`,
    teamName: `Team ${n}`,
    draftSlot: n,
  }));
  return {
    status: "drafting",
    version: 1,
    picksMade: 1,
    picks: [
      {
        pickNo: 1,
        round: 1,
        roundPick: 1,
        draftSlot: 1,
        isKeeper: false,
        auctionAmount: null,
        manager: managers[0],
        player: {
          playerKey: "sleeper:1",
          platformId: "1",
          name: "Ada Gone",
          position: "RB",
          nflTeam: null,
        },
      },
    ],
    onTheClock: { pickNo: 2, round: 1, managerId: "m2" },
    turns: [],
    teams: [
      { managerId: "m2", entries: [] },
      { managerId: "m3", entries: [] },
    ],
    context: {
      draftId: "d",
      leagueId: "L",
      platform: "sleeper",
      managers,
      slotToManagerId: { "1": "m1", "2": "m2", "3": "m3", "4": "m4" },
      tradedPicks: [],
      settings: { teams: 4, rounds: 3, draftType: "snake", reversalRound: 0 },
    },
    ...over,
  } as unknown as DraftSnapshot;
}

const BO = likely("2", "Bucky Irving", "RB", 0.22);
const report = (upcoming: { pickNo: number; likely: LikelyPick[] }[]): AvailabilityReport =>
  ({
    managerId: "m4",
    upcomingPicks: upcoming.map((u) => ({ ...u, managerId: "x", teamSlot: 0 })),
  }) as unknown as AvailabilityReport;

const PLAN: PlanRound[] = [
  {
    round: 1,
    players: [
      { playerId: "sleeper:1", name: "Ada Gone", position: "RB", team: null },
      { playerId: "sleeper:9", name: "Cy Next", position: "WR", team: null },
    ],
    note: "",
  },
];

describe("open squares", () => {
  it("says the likeliest player before the person's turn and nothing after it", () => {
    const squares = openSquares(
      draft(),
      4,
      report([
        { pickNo: 2, likely: [BO] },
        { pickNo: 3, likely: [BO] },
      ]),
      [],
    );
    expect([...squares.keys()].sort()).toEqual(["1:2", "1:3"]);
    expect(squares.get("1:2")).toMatchObject({ name: "B. Irving", detail: "RB · 22%" });
  });

  it("leaves out a player just taken, and a pick already made", () => {
    const squares = openSquares(
      draft(),
      4,
      report([
        { pickNo: 1, likely: [BO] },
        { pickNo: 2, likely: [likely("1", "Ada Gone", "RB", 0.6), BO] },
        { pickNo: 3, likely: [likely("1", "Ada Gone", "RB", 0.6)] },
      ]),
      [],
    );
    expect([...squares.keys()]).toEqual(["1:2"]);
    expect(squares.get("1:2")?.name).toBe("B. Irving");
  });

  it("says positions under 15%", () => {
    const thin = [likely("2", "A", "RB", 0.14), likely("3", "B", "WR", 0.1)];
    const squares = openSquares(draft(), 4, report([{ pickNo: 2, likely: thin }]), []);
    expect(squares.get("1:2")).toMatchObject({ name: "RB or WR", detail: null });
  });

  it("puts a traded pick in its old column under the new owner", () => {
    const traded = draft({
      context: {
        ...draft().context,
        tradedPicks: [{ round: 1, originalManagerId: "m3", ownerManagerId: "m2" }],
      },
    });
    const squares = openSquares(traded, 4, report([{ pickNo: 3, likely: [BO] }]), []);
    expect(squares.get("1:3")?.managerId).toBe("m2");
  });

  it("puts the plan's first free choice in the person's own squares", () => {
    const squares = openSquares(draft(), 4, null, PLAN);
    expect([...squares.keys()]).toEqual(["1:4"]);
    expect(squares.get("1:4")).toMatchObject({ kind: "plan", name: "C. Next", detail: "WR" });
    expect(openSquares(draft(), 4, null, []).size).toBe(0);
  });

  it("says nothing in an auction, a finished draft or another person's report", () => {
    const upcoming = report([{ pickNo: 2, likely: [BO] }]);
    const auction = draft().context;
    const sale = draft({
      context: { ...auction, settings: { ...auction.settings, draftType: "auction" } },
    });
    expect(openSquares(sale, 4, upcoming, PLAN).size).toBe(0);
    expect(openSquares(draft({ status: "complete" }), 4, upcoming, PLAN).size).toBe(0);
    expect(openSquares(draft(), 3, upcoming, []).size).toBe(0);
  });
});

describe("the board", () => {
  const guessing = () => {
    const kept = new Map<string, string>();
    return {
      report: report([{ pickNo: 2, likely: [BO] }]),
      server: {
        serverUrl: "https://x.test",
        token: "t".repeat(24),
        fetch: vi.fn(() => Promise.reject(new Error("offline"))),
      },
      storage: {
        getItem: (k: string) => kept.get(k) ?? null,
        setItem: (k: string, v: string) => void kept.set(k, v),
        removeItem: (k: string) => void kept.delete(k),
      },
    };
  };

  it("draws none without the person's tab (the TV board)", () => {
    render(<LiveGrid snapshot={draft()} slot={4} />);
    expect(screen.queryByText("B. Irving")).toBeNull();
    expect(screen.queryByRole("checkbox", { name: "Likely picks" })).toBeNull();
  });

  it("opens a square's likely players, and the switch is kept on the device", () => {
    const given = guessing();
    render(<LiveGrid snapshot={draft()} slot={4} guessing={given} />);
    fireEvent.click(screen.getByRole("button", { name: /Likely: B\. Irving/ }));
    const card = screen.getByRole("region", { name: "Likely pick" });
    expect(card.textContent).toContain("Pick 2: Team 2");
    expect(card.textContent).toContain("Bucky Irving (RB) 22%");
    expect(card.textContent).toContain("No players yet.");
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("region", { name: "Likely pick" })).toBeNull();
    fireEvent.click(screen.getByRole("checkbox", { name: "Likely picks" }));
    expect(screen.queryByText("B. Irving")).toBeNull();
    expect(given.storage.getItem(LIKELY_KEY)).toBe("off");
  });
});
