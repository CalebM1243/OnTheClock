// @vitest-environment node
/**
 * Gaps in the "My team" sheet's own fill of the league's slots (found by breaking the
 * code on purpose). A wrong sheet during a draft sends the person for a position they
 * already have, so each rule of the server's fill is pinned here.
 */
import { describe, expect, it } from "vitest";

import type { DraftSnapshot, Position, RosterEntry, TeamState } from "../src/core/api.gen";
import { teamSheet } from "../src/core/my-team";

const snapshot = (slots: Record<string, number>, teams = 10): DraftSnapshot =>
  ({
    context: {
      roster: { slots, reserveSlots: 0, positionLimits: {} },
      settings: { teams, draftType: "snake" },
    },
  }) as unknown as DraftSnapshot;

const entry = (
  name: string,
  position: Position | null,
  pickNo: number | null = null,
): RosterEntry =>
  ({
    auctionAmount: null,
    isKeeper: false,
    pickNo,
    player: { name, position },
  }) as unknown as RosterEntry;

const team = (entries: RosterEntry[], openSlots: Record<string, number | undefined>): TeamState =>
  ({ entries, openSlots }) as unknown as TeamState;

const names = (rows: readonly { name: string | null }[]) => rows.map((r) => r.name);

describe("the sheet fills slots the way the server does", () => {
  it("puts a wide receiver in the receiver/tight-end flex before the receiver/back flex", () => {
    const slots = { WR: 1, WRRB_FLEX: 1, REC_FLEX: 1 };
    const sheet = teamSheet(
      snapshot(slots),
      team([entry("A", "WR"), entry("B", "WR"), entry("C", "WR")], {}),
    );
    // A takes WR; B the first flex by name (REC_FLEX); C the other.
    expect(sheet.byPosition).toBe(false);
    expect(sheet.rows.map((r) => [r.slot, r.name])).toEqual([
      ["WR", "A"],
      ["WR/RB", "C"],
      ["WR/TE", "B"],
    ]);
  });

  it("uses the narrowest open slot for a back, then the flex, then the bench, then lists the overflow", () => {
    const slots = { RB: 1, FLEX: 1, BN: 1 };
    const backs = ["A", "B", "C", "D"].map((n) => entry(n, "RB"));
    const sheet = teamSheet(snapshot(slots), team(backs, {}));
    expect(names(sheet.rows)).toEqual(["A", "B"]);
    expect(names(sheet.bench)).toEqual(["C", "D"]); // D fits nowhere but is not dropped
    expect(sheet.benchOpen).toBe(0);
    expect(sheet.byPosition).toBe(false);
  });

  it("counts the bench spots still open, and never a negative number", () => {
    const slots = { RB: 1, BN: 3 };
    const one = teamSheet(snapshot(slots), team([entry("A", "RB"), entry("B", "RB")], { BN: 2 }));
    expect(one.benchOpen).toBe(2);
    expect(names(one.bench)).toEqual(["B"]);
  });

  it("puts a player with no position on the bench", () => {
    const sheet = teamSheet(snapshot({ QB: 1, BN: 1 }), team([entry("Mystery", null)], { QB: 1 }));
    expect(names(sheet.rows)).toEqual([null]);
    expect(names(sheet.bench)).toEqual(["Mystery"]);
  });

  it("never gives a player to a slot it does not know, and still shows the slot as open", () => {
    const sheet = teamSheet(
      snapshot({ QB: 1, MYSTERY: 1 }),
      team([entry("A", "QB")], { MYSTERY: 1 }),
    );
    expect(sheet.byPosition).toBe(false);
    expect(sheet.rows.map((r) => r.name)).toEqual(["A", null]);
  });

  it("lets a slot of 0 places be", () => {
    const sheet = teamSheet(snapshot({ QB: 1, K: 0, BN: 0 }), team([entry("A", "QB")], {}));
    expect(sheet.rows).toHaveLength(1);
    expect(sheet.benchOpen).toBe(0);
  });
});

describe("agreeing with the server about what is open", () => {
  it("ignores slots the server lists as none, and counts those it lists", () => {
    const slots = { QB: 1, RB: 2 };
    const mine = [entry("A", "QB"), entry("B", "RB")];
    expect(teamSheet(snapshot(slots), team(mine, { RB: 1 })).byPosition).toBe(false);
    expect(teamSheet(snapshot(slots), team(mine, { RB: 1, QB: 0, K: undefined })).byPosition).toBe(
      false,
    );
    expect(teamSheet(snapshot(slots), team(mine, { RB: 2 })).byPosition).toBe(true);
    expect(teamSheet(snapshot(slots), team(mine, { RB: 1, WR: 1 })).byPosition).toBe(true);
    expect(teamSheet(snapshot(slots), team(mine, {})).byPosition).toBe(true);
  });

  it("lists everyone by position when it disagrees, unknown positions last", () => {
    const mine = [
      entry("K1", "K"),
      entry("Q", "QB"),
      entry("X", null),
      entry("W", "WR"),
      entry("R", "RB"),
    ];
    const sheet = teamSheet(snapshot({ QB: 1, WR: 5 }), team(mine, { QB: 1, WR: 5 }));
    expect(sheet.byPosition).toBe(true);
    expect(sheet.rows.map((r) => [r.slot, r.name])).toEqual([
      ["QB", "Q"],
      ["RB", "R"],
      ["WR", "W"],
      ["K", "K1"],
      ["?", "X"],
    ]);
    expect(sheet.bench).toEqual([]);
    expect(sheet.benchOpen).toBe(0);
  });
});

describe("what each row says about the pick", () => {
  it("gives the pick as round and place, or nothing when the draft gave none", () => {
    const sheet = teamSheet(
      snapshot({ QB: 1, RB: 1 }),
      team([entry("A", "QB", 13), entry("B", "RB", null)], {}),
    );
    expect(sheet.rows.map((r) => r.pick)).toEqual(["2.03", null]);
    expect(sheet.summary).toBe("My team: 2 of 2");
  });
});

describe("an auction pick's price", () => {
  it("shows the price paid in dollars, and a keeper as a keeper, only in an auction", () => {
    const auction = snapshot({ QB: 1, RB: 1 });
    (auction.context.settings as { draftType: string }).draftType = "auction";
    const paid = { ...entry("A", "QB", 13), auctionAmount: 23 } as RosterEntry;
    const kept = { ...entry("B", "RB", 14), isKeeper: true, auctionAmount: 9 } as RosterEntry;
    const sheet = teamSheet(auction, team([paid, kept], {}));
    expect(sheet.rows.map((r) => r.pick)).toEqual(["$23", "keeper"]);
    // The same price in a snake draft is not shown as money.
    const snake = teamSheet(snapshot({ QB: 1 }), team([paid], {}));
    expect(snake.rows[0]?.pick).toBe("2.03");
    // An auction player with no price falls back to the pick.
    const free = teamSheet(auction, team([entry("C", "QB", 13)], {}));
    expect(free.rows[0]?.pick).toBe("2.03");
  });
});
