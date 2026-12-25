// @vitest-environment node
/**
 * Gaps in the "My team" sheet's own fill of the league's slots (found by breaking the
 * code on purpose). A wrong sheet during a draft sends the person for a position they
 * already have, so each rule of the server's fill is pinned here.
 */
import { describe, expect, it } from "vitest";

import type { DraftSnapshot, Position, RosterEntry, TeamState } from "../src/core/api.gen";
import { openNow, teamSheet } from "../src/core/my-team";

const snapshot = (
  slots: Record<string, number>,
  teams = 10,
  auctionRounds?: number,
): DraftSnapshot =>
  ({
    context: {
      roster: { slots, reserveSlots: 0, positionLimits: {} },
      settings: {
        teams,
        draftType: auctionRounds === undefined ? "snake" : "auction",
        rounds: auctionRounds ?? 15,
      },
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

describe("a WR/RB slot beside a WR/TE slot", () => {
  const slots = { RB: 2, WR: 2, TE: 1, WRRB_FLEX: 1, REC_FLEX: 1, BN: 2 };
  const picks: Position[] = ["RB", "WR", "WR", "WR", "TE", "TE"];
  const players = picks.map((position, i) => entry(`P${i + 1}`, position, i + 1));

  it("moves a receiver along so that the second tight end starts", () => {
    // The server leaves the third receiver in WR/TE, benches P6 and calls WR/RB open.
    const mine = team(players, { RB: 1, WRRB_FLEX: 1, BN: 1 });
    const sheet = teamSheet(snapshot(slots), mine);
    expect(sheet.byPosition).toBe(false);
    expect(sheet.rows.map((r) => [r.slot, r.name])).toEqual([
      ["RB", "P1"],
      ["RB", null],
      ["WR", "P2"],
      ["WR", "P3"],
      ["TE", "P5"],
      ["WR/RB", "P4"],
      ["WR/TE", "P6"],
    ]);
    expect(sheet.bench).toEqual([]);
    expect(sheet.benchOpen).toBe(2);
    expect(openNow(snapshot(slots), mine)).toEqual({ RB: 1, BN: 2 });
  });

  it("also agrees with a server that moves players itself, and leaves any other count alone", () => {
    const moved = team(players, { RB: 1, BN: 2 });
    expect(teamSheet(snapshot(slots), moved).byPosition).toBe(false);
    const other = team(players, { QB: 1 });
    expect(teamSheet(snapshot(slots), other).byPosition).toBe(true);
    expect(openNow(snapshot(slots), other)).toEqual({ QB: 1 });
  });

  it("always fills as many starting slots as can be, and changes nothing without crossing slots", () => {
    const takes: Record<string, string[]> = {
      QB: ["QB"],
      RB: ["RB"],
      WR: ["WR"],
      TE: ["TE"],
      WRRB_FLEX: ["RB", "WR"],
      REC_FLEX: ["WR", "TE"],
      FLEX: ["RB", "WR", "TE"],
      SUPER_FLEX: ["QB", "RB", "WR", "TE"],
    };
    const most = (free: readonly string[], left: readonly string[]): number => {
      const [first, ...rest] = left;
      if (first === undefined) return 0;
      let best = most(free, rest);
      for (const slot of new Set(free.filter((s) => takes[s]!.includes(first)))) {
        const others = [...free];
        others.splice(others.indexOf(slot), 1);
        best = Math.max(best, 1 + most(others, rest));
      }
      return best;
    };
    let seed = 7;
    const next = (n: number): number => {
      seed = (seed * 48271) % 2147483647;
      return seed % n;
    };
    let gained = 0;
    for (const crossing of [true, false]) {
      const kinds = Object.keys(takes).filter((s) => crossing || s !== "REC_FLEX");
      for (let round = 0; round < 150; round += 1) {
        const league: Record<string, number> = { BN: 8 };
        for (const kind of kinds) if (next(2) === 1) league[kind] = 1;
        const drafted = Array.from({ length: 1 + next(6) }, (_, i) =>
          entry(`P${i}`, (["QB", "RB", "WR", "TE"] as const)[next(4)]!),
        );
        // What the server counts: never moving a player.
        const order = Object.keys(league)
          .filter((s) => s !== "BN")
          .sort((a, b) => takes[a]!.length - takes[b]!.length || (a < b ? -1 : 1));
        const taken = new Set<string>();
        for (const one of drafted) {
          const slot = order.find(
            (s) => !taken.has(s) && takes[s]!.includes(one.player.position ?? ""),
          );
          if (slot !== undefined) taken.add(slot);
        }
        const server = Object.fromEntries(
          Object.keys(league)
            .map((s) => [s, s === "BN" ? 8 - (drafted.length - taken.size) : taken.has(s) ? 0 : 1])
            .filter(([, n]) => (n as number) > 0),
        ) as Record<string, number>;
        const open = openNow(snapshot(league), team(drafted, server));
        const started = order.filter((s) => open[s as keyof typeof open] === undefined).length;
        const positions = drafted.map((one) => one.player.position as string);
        expect(started).toBe(most(order, positions));
        expect(open.BN).toBe(8 - (drafted.length - started));
        if (crossing) gained += started - taken.size;
        else expect(open).toEqual(server);
      }
    }
    expect(gained).toBeGreaterThan(0);
  });
});

describe("the count in the team line", () => {
  const slots = { RB: 1, BN: 14 };
  const line = (n: number, snap = snapshot(slots)): string =>
    teamSheet(
      snap,
      team(
        Array.from({ length: n }, (_, i) => entry(`P${i}`, null)),
        {},
      ),
    ).summary;

  it("says how many players are over the limit, never 17 of 15", () => {
    expect(line(14)).toBe("My team: 14 of 15");
    expect(line(15)).toBe("My team: 15 of 15");
    expect(line(17)).toBe("My team: 17 players, 2 over the limit");
  });

  it("counts an auction's rounds when there are fewer than the roster has spots", () => {
    expect(line(4, snapshot(slots, 10, 10))).toBe("My team: 4 of 10");
    expect(line(4, snapshot(slots, 10, 20))).toBe("My team: 4 of 15");
  });
});
