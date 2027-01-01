/** Practice: the players you keep taking, and how you start (issue #2066). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { habitsOf, kindsOf } from "../src/practice/habits";
import { PastDrafts } from "../src/practice/Past";
import type { PastDraft, PastPlayer } from "../src/practice/past-list";

afterEach(cleanup);

const player = (
  name: string,
  position: string,
  at: string,
  playerId: string | null = name,
): PastPlayer => ({ playerId, name, position, nflTeam: null, at });

const TEAM = [
  player("Bijan", "RB", "1.02"),
  player("Chase", "WR", "2.11"),
  player("London", "WR", "3.02"),
  player("Kelce", "TE", "4.11"),
];

function draft(n: number, extra: Partial<PastDraft> = {}): PastDraft {
  return {
    draftId: `practice-${n.toString(16).padStart(32, "0")}`,
    at: 1_798_000_000_000 + n,
    kind: "k",
    label: "12 teams · PPR",
    teams: 12,
    auction: false,
    slot: 2,
    grade: "B+",
    rank: 3,
    playoffs: 0.6,
    helped: 0,
    choices: [],
    team: TEAM,
    ...extra,
  };
}

const many = (n: number, extra: Partial<PastDraft> = {}): PastDraft[] =>
  Array.from({ length: n }, (_, i) => draft(i + 1, extra));

describe("habits from the kept drafts", () => {
  it("counts players and says the range of picks, most often and earliest first", () => {
    const habits = habitsOf(
      [
        draft(1),
        draft(2, { team: [player("Bijan", "RB", "1.10"), player("Chase", "WR", "2.04")] }),
        draft(3, { team: [player("Chase", "WR", "3.01"), player("Nobody", "K", "9.01")] }),
      ],
      "k",
    );
    expect(habits.players.map((p) => [p.player.name, p.count, p.from, p.to])).toEqual([
      ["Chase", 3, "2.04", "3.01"],
      ["Bijan", 2, "1.02", "1.10"],
    ]);
  });

  it("says an auction by price, and its start by the biggest buys", () => {
    const bought = (price: number) => [
      player("Kicker", "K", "$1"),
      player("Bijan", "RB", `$${price}`),
      player("Chase", "WR", "$40"),
      player("Kelce", "TE", "$12"),
    ];
    const habits = habitsOf(
      [61, 45, 9].map((price, i) => draft(i + 1, { auction: true, team: bought(price) })),
      "k",
    );
    expect(habits.players[0]).toMatchObject({ from: "$9", to: "$61" });
    expect(habits.starts).toEqual([{ positions: "RB, WR, TE", count: 2 }]);
    expect(habits.spots).toEqual([]);
  });

  it("matches a player kept without an id by name and position", () => {
    const habits = habitsOf(
      [
        draft(1, { team: [player("Bijan", "RB", "1.01", "9509")] }),
        draft(2, { team: [player("Bijan", "RB", "1.03", null)] }),
        draft(3, { team: [player("Bijan", "WR", "1.04", null)] }),
      ],
      "k",
    );
    expect(habits.players.map((p) => [p.key, p.count])).toEqual([["9509", 2]]);
  });

  it("leaves out drafts Finish for me mostly took, and only those", () => {
    const habits = habitsOf([draft(1, { helped: 1 }), draft(2, { helped: 2 })], "k");
    expect([habits.drafts, habits.leftOut]).toEqual([1, 1]);
  });

  it("gives every start that is as usual, and none when all differ", () => {
    const rb = [player("A", "RB", "1.01"), player("B", "RB", "2.01"), player("C", "RB", "3.01")];
    const tied = habitsOf([...many(2), draft(3, { team: rb }), draft(4, { team: rb })], "k");
    expect(tied.starts.map((s) => s.count)).toEqual([2, 2]);
    expect(habitsOf([draft(1), draft(2, { team: rb })], "k").starts).toEqual([]);
  });

  it("keeps one kind's drafts apart from the others, and lists grades by spot as they were", () => {
    const past = [
      draft(1, { grade: "B" }),
      draft(2, { grade: "A-", slot: 7 }),
      draft(3, { grade: "A", playoffs: null }),
      draft(4, { kind: "other", label: "10 teams · PPR" }),
      draft(5, { kind: "auction", auction: true }),
    ];
    expect(habitsOf(past, "k").drafts).toBe(3);
    expect(habitsOf(past, "k").spots).toEqual([
      {
        slot: 2,
        results: [
          { grade: "A", playoffs: null },
          { grade: "B", playoffs: 0.6 },
        ],
      },
      { slot: 7, results: [{ grade: "A-", playoffs: 0.6 }] },
    ]);
    expect(kindsOf(past).map((k) => k.label)).toEqual([
      "12 teams · PPR · Auction",
      "10 teams · PPR",
      "12 teams · PPR",
    ]);
  });

  it("tells two kinds with the same words apart", () => {
    const labels = kindsOf([draft(1), draft(2, { kind: "j" })]).map((k) => k.label);
    expect(labels).toEqual(["12 teams · PPR", "12 teams · PPR (2)"]);
  });
});

async function open(): Promise<void> {
  const row = screen.getByText("Your practice drafts so far").closest("details");
  if (row === null) throw new Error("no row");
  row.open = true;
  fireEvent(row, new Event("toggle"));
  await screen.findByText(/see your habits|Your own \d+ drafts/);
}

const shown = (past: readonly PastDraft[]) =>
  render(<PastDrafts past={past} onClear={() => undefined} />);

describe("the row above the past drafts", () => {
  it("is not there with no drafts, and is closed until opened", () => {
    expect(shown([]).container.childElementCount).toBe(0);
    cleanup();
    shown(many(3));
    expect(screen.queryByText("Players you keep taking")).toBeNull();
  });

  it("asks for more drafts under three, and says how many were left out", async () => {
    shown([draft(1), draft(2), draft(3, { helped: 4 })]);
    await open();
    expect(
      screen.getByText("Practice 1 more time with these settings to see your habits."),
    ).toBeTruthy();
    expect(screen.getByText(/1 draft is left out/)).toBeTruthy();
  });

  it("shows the three parts for three drafts of a league", async () => {
    shown(many(3, { kind: "sleeper:1" }));
    await open();
    for (const name of ["Players you keep taking", "How you start", "By draft spot"])
      expect(screen.getByRole("heading", { name })).toBeTruthy();
    expect(screen.getByText("RB, WR, WR")).toBeTruthy();
    expect(screen.getByText("Spot 2", { selector: "dt" })).toBeTruthy();
  });

  it("shows eight players, then all, and moves focus to the first new one", async () => {
    const team = Array.from({ length: 12 }, (_, i) => player(`P${i + 10}`, "RB", `${i + 1}.01`));
    const { container } = shown(many(30, { team }));
    await open();
    const rows = () => container.querySelectorAll(".otp-habits-players li");
    expect(rows()).toHaveLength(8);
    fireEvent.click(screen.getByRole("button", { name: "Show all 12" }));
    expect(rows()).toHaveLength(12);
    expect(document.activeElement).toBe(rows()[8]);
  });

  it("chooses between kinds, the newest draft's first", async () => {
    shown([...many(3), draft(9, { kind: "espn:2", label: "10 teams · ESPN league" })]);
    await open();
    expect(screen.getByText(/Practice 2 more times with this league/)).toBeTruthy();
    fireEvent.change(screen.getByRole("combobox", { name: "Drafts with" }), {
      target: { value: "k" },
    });
    expect(screen.getByText(/Your own 3 drafts/)).toBeTruthy();
  });

  it("goes with the list when the list is cleared while open", async () => {
    const view = shown(many(3));
    await open();
    view.rerender(<PastDrafts past={[]} onClear={() => undefined} />);
    expect(screen.queryByText("Players you keep taking")).toBeNull();
  });
});
