import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { AvailabilityReport, DraftPick, DraftSnapshot } from "../src/core/api.gen";
import {
  gapOf,
  gapWords,
  rememberUsual,
  runOf,
  runWords,
  sincePicks,
  sinceWords,
  type UsualPicks,
} from "../src/core/since";
import type { DraftState, DraftStore } from "../src/core/state";
import { liveBoard } from "../src/dashboard/live-board";
import { LivePanel } from "../src/ui/LivePanel";
import { NOW, auctionState, demoState } from "./helpers";

afterEach(cleanup);

const manager = (slot: number) => ({
  platformId: `m${slot}`,
  displayName: null,
  teamName: `Team name ${slot}`,
  draftSlot: slot,
  userId: null,
  hasAccount: null,
  division: null,
});

function pick(pickNo: number, teams = 12, over: Partial<DraftPick> = {}): DraftPick {
  const round = Math.ceil(pickNo / teams);
  const inRound = pickNo - (round - 1) * teams;
  const slot = round % 2 === 1 ? inRound : teams + 1 - inRound;
  return {
    pickNo,
    round,
    roundPick: inRound,
    draftSlot: slot,
    manager: manager(slot),
    player: {
      name: `Player Number${pickNo}`,
      position: "RB",
      platformId: `p${pickNo}`,
      playerKey: `sleeper:p${pickNo}`,
      nflTeam: null,
    },
    isKeeper: false,
    auctionAmount: null,
    ...over,
  } as unknown as DraftPick;
}

const at = (pickNo: number, position: string | null, over: Partial<DraftPick> = {}) => {
  const base = pick(pickNo, 12, over);
  return { ...base, player: { ...base.player, position } } as DraftPick;
};

function draft(
  picks: readonly DraftPick[],
  { teams = 12, type = "snake", status = "drafting" } = {},
): DraftSnapshot {
  const slots = Array.from({ length: teams }, (_, i) => i + 1);
  return {
    status,
    picks,
    onTheClock: null,
    turns: [],
    context: {
      settings: { teams, rounds: 15, draftType: type },
      managers: slots.map(manager),
      slotToManagerId: Object.fromEntries(slots.map((s) => [String(s), `m${s}`])),
    },
  } as unknown as DraftSnapshot;
}

const picks = (n: number) => Array.from({ length: n }, (_, i) => pick(i + 1));
const NONE: UsualPicks = new Map();
const report = (...players: (readonly [string, number])[]) =>
  ({
    players: players.map(([playerId, adp]) => ({ playerId, adp })),
  }) as unknown as AvailabilityReport;

describe("the usual picks kept from the reports", () => {
  it("adds every listed player, under his bare id", () => {
    const kept = rememberUsual(NONE, report(["p1", 3.4], ["sleeper:p2", 20]));
    expect([...kept]).toEqual([
      ["p1", 3.4],
      ["p2", 20],
    ]);
  });

  it("keeps the first number it heard for a player", () => {
    const first = rememberUsual(NONE, report(["p1", 3.4]));
    expect(rememberUsual(first, report(["p1", 9])).get("p1")).toBe(3.4);
  });

  it("gives the same map back when a report says nothing new", () => {
    const first = rememberUsual(NONE, report(["p1", 3.4]));
    expect(rememberUsual(first, report(["p1", 3.4]))).toBe(first);
    expect(rememberUsual(first, null)).toBe(first);
    expect(rememberUsual(first, report())).toBe(first);
  });

  it("does not change the map it was given", () => {
    const first = rememberUsual(NONE, report(["p1", 3.4]));
    rememberUsual(first, report(["p2", 8]));
    expect(first.size).toBe(1);
    expect(NONE.size).toBe(0);
  });

  it("leaves out a number that is no pick", () => {
    const kept = rememberUsual(NONE, report(["a", 0], ["b", -4], ["c", Number.NaN], ["d", 1]));
    expect([...kept.keys()]).toEqual(["d"]);
  });
});

describe("how far from his usual pick a player went", () => {
  it("says a reach from half a round on", () => {
    expect(gapOf(20, 26, 12)).toEqual({ kind: "early", picks: 6 });
    expect(gapOf(20, 25, 12)).toBeNull();
  });

  it("says a fall the same way", () => {
    expect(gapOf(30, 20, 12)).toEqual({ kind: "late", picks: 10 });
    expect(gapOf(24, 20, 12)).toBeNull();
  });

  it("asks for a fifth of the usual pick as well: late on, a dozen picks is ordinary", () => {
    expect(gapOf(100, 110, 12)).toBeNull();
    expect(gapOf(100, 125, 12)).toEqual({ kind: "early", picks: 25 });
    expect(gapOf(130, 110, 12)).toBeNull();
    expect(gapOf(133, 110, 12)).toEqual({ kind: "late", picks: 23 });
  });

  it("rounds a usual pick with a fraction", () => {
    expect(gapOf(10, 16.4, 12)).toEqual({ kind: "early", picks: 6 });
    expect(gapOf(10, 15.4, 12)).toBeNull();
  });

  it("says nothing without a usual pick, or with a broken one", () => {
    for (const usual of [null, 0, -3, Number.NaN, Number.POSITIVE_INFINITY]) {
      expect(gapOf(10, usual, 12)).toBeNull();
    }
    expect(gapOf(10, 30, 0)).toBeNull();
  });

  it("needs at least one pick in a two-team draft", () => {
    expect(gapOf(4, 4.4, 2)).toBeNull();
    expect(gapOf(4, 5, 2)).toEqual({ kind: "early", picks: 1 });
  });

  it("is worded in picks", () => {
    expect(gapWords({ kind: "early", picks: 12 })).toBe("12 picks early");
    expect(gapWords({ kind: "late", picks: 1 })).toBe("1 pick late");
  });
});

describe("a position going fast", () => {
  const of = (...positions: (string | null)[]) => positions.map((position) => ({ position }));

  it("is three of the latest five", () => {
    expect(runOf(of("RB", "WR", "RB", "QB", "RB"))).toEqual({ position: "RB", count: 3, of: 5 });
    expect(runOf(of("RB", "WR", "RB", "QB", "TE"))).toBeNull();
  });

  it("looks at the latest five only", () => {
    expect(runOf(of("WR", "QB", "TE", "K", "DEF", "RB", "RB", "RB"))).toBeNull();
  });

  it("counts what there is when fewer than five were made", () => {
    expect(runOf(of("QB", "QB", "QB"))).toEqual({ position: "QB", count: 3, of: 3 });
    expect(runOf(of("QB", "QB"))).toBeNull();
    expect(runOf([])).toBeNull();
  });

  it("passes over a player with no position", () => {
    expect(runOf(of(null, null, null, "RB", "RB"))).toBeNull();
  });

  it("is said with the position's letters", () => {
    expect(runWords({ position: "RB", count: 4, of: 5 })).toBe("4 of the last 5 picks were RBs");
  });
});

describe("the picks since the person's own", () => {
  it("is every pick so far before their first", () => {
    const since = sincePicks(draft(picks(3)), 7, NONE)!;
    expect(since.sincePick).toBe(false);
    expect(since.picks.map((p) => p.pickNo)).toEqual([3, 2, 1]);
    expect(sinceWords(since)).toBe("RB run · 3 so far");
  });

  it("starts after their latest pick, latest first", () => {
    const since = sincePicks(draft(picks(22)), 7, NONE)!;
    expect(since.sincePick).toBe(true);
    // Slot 7 of 12 picks 7th and 18th.
    expect(since.picks.map((p) => p.pickNo)).toEqual([22, 21, 20, 19]);
    expect(since.picks.map((p) => p.label)).toEqual(["2.10", "2.09", "2.08", "2.07"]);
  });

  it("is empty right after their pick", () => {
    const since = sincePicks(draft(picks(18)), 7, NONE)!;
    expect(since.picks).toEqual([]);
    expect(sinceWords(since)).toBe("");
  });

  it("goes by who made the pick: a pick traded away is not theirs, one traded for is", () => {
    const away = picks(9).map((p) => (p.pickNo === 7 ? { ...p, manager: manager(2) } : p));
    expect(sincePicks(draft(away), 7, NONE)!.sincePick).toBe(false);
    const got = picks(9).map((p) => (p.pickNo === 8 ? { ...p, manager: manager(7) } : p));
    expect(sincePicks(draft(got), 7, NONE)!.picks.map((p) => p.pickNo)).toEqual([9]);
  });

  it("names the team that made each pick", () => {
    const traded = picks(3).map((p) => (p.pickNo === 3 ? { ...p, manager: manager(9) } : p));
    const since = sincePicks(draft(traded), 7, NONE)!;
    expect(since.picks.map((p) => p.by)).toEqual(["Team name 9", "Team name 2", "Team name 1"]);
  });

  it("leaves keepers out: nobody picked them tonight", () => {
    const kept = pick(90, 12, { isKeeper: true });
    const mine = pick(91, 12, { isKeeper: true, manager: manager(7) });
    const since = sincePicks(draft([...picks(2), kept, mine]), 7, NONE)!;
    expect(since.picks.map((p) => p.pickNo)).toEqual([2, 1]);
    expect(since.sincePick).toBe(false);
  });

  it("reads picks in whatever order the board lists them", () => {
    const since = sincePicks(draft([...picks(21)].reverse()), 7, NONE)!;
    expect(since.picks.map((p) => p.pickNo)).toEqual([21, 20, 19]);
  });

  it("counts the positions, most first, ties in the order they went", () => {
    const made = [at(1, "WR"), at(2, "RB"), at(3, "QB"), at(4, "RB"), at(5, null), at(6, "QB")];
    expect(sincePicks(draft(made), 7, NONE)!.counts).toEqual([
      ["RB", 2],
      ["QB", 2],
      ["WR", 1],
    ]);
  });

  it("says how far each went from his usual pick, when a report named it", () => {
    const usual = new Map([
      ["p1", 9],
      ["p2", 2.2],
    ]);
    const [third, second, first] = sincePicks(draft(picks(3)), 7, usual)!.picks;
    expect(first).toMatchObject({ usual: 9, gap: { kind: "early", picks: 8 } });
    expect(second).toMatchObject({ usual: 2.2, gap: null });
    expect(third).toMatchObject({ usual: null, gap: null });
  });

  it("carries what a picture and a tag go by", () => {
    const made = [pick(1, 12, { player: { ...pick(1).player, nflTeam: "KC" } })];
    expect(sincePicks(draft(made), 7, NONE)!.picks[0]).toMatchObject({
      key: "sleeper:p1",
      nflTeam: "KC",
      name: "Player Number1",
    });
  });

  it("is nothing in an auction, after the draft, before it, or without a team", () => {
    expect(sincePicks(draft(picks(3), { type: "auction" }), 7, NONE)).toBeNull();
    expect(sincePicks(draft(picks(3), { status: "complete" }), 7, NONE)).toBeNull();
    expect(sincePicks(draft([], { status: "pre_draft" }), 7, NONE)).toBeNull();
    expect(sincePicks(draft(picks(3)), null, NONE)).toBeNull();
    expect(sincePicks(draft(picks(3)), 13, NONE)).toBeNull();
    expect(sinceWords(null)).toBe("");
  });

  it("goes on while the draft is paused", () => {
    expect(sincePicks(draft(picks(3), { status: "paused" }), 7, NONE)!.picks).toHaveLength(3);
  });

  it("is worded with the count, and a run in front", () => {
    const quiet = [at(19, "WR"), at(20, "RB"), at(21, "QB")];
    expect(sinceWords(sincePicks(draft([...picks(18), ...quiet]), 7, NONE))).toBe(
      "3 since your pick",
    );
    const run = [at(19, "TE"), at(20, "TE"), at(21, "TE")];
    expect(sinceWords(sincePicks(draft([...picks(18), ...run]), 7, NONE))).toBe(
      "TE run · 3 since your pick",
    );
  });
});

describe("the board's two ways", () => {
  const body = (snapshot: DraftSnapshot, view: "since" | "grid", seen: string[] = []) =>
    liveBoard(snapshot, 7).body(view, (next) => seen.push(next));

  it("offers no choice while there is nothing since their pick", async () => {
    render(body(draft(picks(18)), "since"));
    expect(screen.queryByRole("radiogroup")).toBeNull();
    expect(await screen.findByRole("region", { name: "Draft board" })).toBeTruthy();
  });

  it("offers none in an auction or without a team", () => {
    render(liveBoard(draft(picks(3), { type: "auction" }), 7).body("since", () => undefined));
    render(liveBoard(draft(picks(3)), null).body("since", () => undefined));
    expect(screen.queryByRole("radiogroup")).toBeNull();
  });

  it("lists the picks, latest first, each with its team", () => {
    render(body(draft(picks(21)), "since"));
    const list = screen.getByRole("list", { name: "Since your pick" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows.map((row) => row.querySelector(".otd-since-no")?.textContent)).toEqual([
      "2.09",
      "2.08",
      "2.07",
    ]);
    expect(rows[0]?.textContent).toContain("Player Number21");
    expect(rows[0]?.textContent).toContain("Team name 4");
    expect(screen.getByText("3 of the last 3 picks were RBs")).toBeTruthy();
    expect(screen.getByText("3 picks")).toBeTruthy();
  });

  it("is headed 'Picks so far' before their first pick", () => {
    render(body(draft(picks(1)), "since"));
    expect(screen.getByRole("list", { name: "Picks so far" })).toBeTruthy();
    expect(screen.getByRole("radio", { name: "Picks so far" })).toBeTruthy();
    expect(screen.getByText("1 pick")).toBeTruthy();
  });

  it("says a reach and a fall beside the player, with his usual pick", () => {
    const usual = new Map([
      ["p19", 40.6],
      ["p20", 8],
      ["p21", 22],
    ]);
    render(liveBoard(draft(picks(21)), 7, usual).body("since", () => undefined));
    const gaps = [...document.querySelectorAll(".otd-since-row")].map(
      (row) => row.querySelector(".otd-since-gap")?.textContent ?? null,
    );
    expect(gaps).toEqual([null, "12 picks lateAvg pick 8", "22 picks earlyAvg pick 41"]);
  });

  it("marks the chosen way and tells the panel of the other", () => {
    const seen: string[] = [];
    render(body(draft(picks(21)), "since", seen));
    const [since, grid] = screen.getAllByRole("radio");
    expect(since?.getAttribute("aria-checked")).toBe("true");
    expect(since?.tabIndex).toBe(0);
    expect(grid?.getAttribute("aria-checked")).toBe("false");
    expect(grid?.tabIndex).toBe(-1);
    fireEvent.click(grid!);
    expect(seen).toEqual(["grid"]);
  });

  it("moves with the arrow keys, round the ends", () => {
    const seen: string[] = [];
    render(body(draft(picks(21)), "since", seen));
    const group = screen.getByRole("radiogroup", { name: "Board view" });
    fireEvent.keyDown(group, { key: "ArrowRight" });
    fireEvent.keyDown(group, { key: "ArrowLeft" });
    fireEvent.keyDown(group, { key: "ArrowDown" });
    fireEvent.keyDown(group, { key: "Enter" });
    expect(seen).toEqual(["grid", "grid", "grid"]);
    cleanup();
    seen.length = 0;
    render(body(draft(picks(21)), "grid", seen));
    fireEvent.keyDown(screen.getByRole("radiogroup"), { key: "ArrowUp" });
    expect(seen).toEqual(["since"]);
  });

  it("shows the grid in its way", async () => {
    render(body(draft(picks(21)), "grid"));
    expect(screen.queryByRole("list", { name: "Since your pick" })).toBeNull();
    expect(await screen.findByRole("region", { name: "Draft board" })).toBeTruthy();
  });
});

describe("on the live draft page", () => {
  function page(first: DraftState, slot: number | null = 7, board = true) {
    let state = first;
    const heard = new Set<(next: DraftState) => void>();
    const store = {
      get state() {
        return state;
      },
      subscribe: (listener: (next: DraftState) => void) => {
        heard.add(listener);
        return () => heard.delete(listener);
      },
    } as unknown as DraftStore;
    const none = () => undefined;
    const shown = render(
      <LivePanel
        store={store}
        slot={slot}
        onChooseSlot={none}
        onRetry={none}
        now={() => NOW}
        {...(board ? { board: liveBoard } : {})}
      />,
    );
    const say = async (next: DraftState) =>
      act(() => {
        state = next;
        for (const listener of heard) listener(next);
      });
    return { ...shown, say };
  }
  const line = () => document.querySelector<HTMLButtonElement>(".otc-taken");
  const since = () => line()?.querySelector(".otc-taken-since")?.textContent ?? null;

  it("says how many picks were made since theirs, beside the latest", () => {
    page(demoState({ picksMade: 26 }));
    expect(line()?.querySelector(".otc-taken-names")?.textContent).toMatch(/^Just taken: /);
    expect(since()).toMatch(/8 since your pick$/);
  });

  it("says nothing of the kind right after their pick", () => {
    page(demoState({ picksMade: 18 }));
    expect(line()).not.toBeNull();
    expect(since()).toBeNull();
  });

  it("says nothing without a team, and has no line on their turn or in an auction", () => {
    page(demoState({ picksMade: 26 }), null);
    expect(since()).toBeNull();
    cleanup();
    page(demoState({ picksMade: 30 }));
    expect(line()).toBeNull();
    cleanup();
    page(auctionState());
    expect(line()).toBeNull();
  });

  it("opens the Board tab on those picks, and the whole board is one press away", async () => {
    page(demoState({ picksMade: 26 }));
    fireEvent.click(line()!);
    expect(screen.getByRole("tab", { name: "Board" }).getAttribute("aria-selected")).toBe("true");
    const list = screen.getByRole("list", { name: "Since your pick" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(8);
    fireEvent.click(screen.getByRole("radio", { name: "Whole board" }));
    expect(screen.queryByRole("list", { name: "Since your pick" })).toBeNull();
    expect(await screen.findByRole("region", { name: "Draft board" })).toBeTruthy();
  });

  it("opens on the grid from the tab itself, and remembers the way chosen", () => {
    page(demoState({ picksMade: 26 }));
    fireEvent.click(screen.getByRole("tab", { name: "Board" }));
    expect(screen.queryByRole("list", { name: "Since your pick" })).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "Since your pick" }));
    fireEvent.click(screen.getByRole("tab", { name: "Advice" }));
    fireEvent.click(screen.getByRole("tab", { name: "Board" }));
    expect(screen.getByRole("list", { name: "Since your pick" })).toBeTruthy();
  });

  it("keeps a player's usual pick from the report in which he was still free", async () => {
    const after = demoState({ picksMade: 21 });
    const went = after.live!.snapshot.picks.find((p) => p.pickNo === 20)!;
    const bare = went.player.playerKey.replace("sleeper:", "");
    const before = structuredClone(demoState({ picksMade: 19 }));
    const listed = before.report!.players.find((p) => p.playerId.replace("sleeper:", "") === bare);
    expect(listed).toBeDefined();
    (listed as { adp: number }).adp = 61.2;
    // Once he is taken the reports no longer list him.
    expect(after.report!.players.some((p) => p.playerId.replace("sleeper:", "") === bare)).toBe(
      false,
    );
    const { say } = page(before);
    await say(after);
    fireEvent.click(line()!);
    const rows = [...document.querySelectorAll(".otd-since-row")];
    expect(rows).toHaveLength(3);
    expect(rows[1]?.textContent).toContain(went.player.name);
    expect(rows[1]?.querySelector(".otd-since-gap")?.textContent).toBe("41 picks earlyAvg pick 61");
  });

  it("has no such line on a page without a board", () => {
    page(demoState({ picksMade: 26 }), 7, false);
    expect(line()).toBeNull();
  });
});
