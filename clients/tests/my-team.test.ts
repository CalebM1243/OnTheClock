// @vitest-environment node
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import type { DraftSnapshot, Position, RosterEntry, TeamState } from "../src/core/api.gen";
import { slotName } from "../src/core/format";
import { teamSheet } from "../src/core/my-team";

interface Pick {
  readonly pickNo: number;
  readonly team: number;
  readonly name: string;
  readonly position: Position | null;
}

interface Recorded {
  readonly teams: number;
  readonly picks: readonly Pick[];
  readonly lineups: Record<
    string,
    { slots: Record<string, number>; openAfterPick: Record<string, number>[] }
  >;
}

const recorded = JSON.parse(
  readFileSync(fileURLToPath(new URL("fixtures/team-slots-10x15.json", import.meta.url)), "utf8"),
) as Recorded;

function snapshot(
  slots: Record<string, number>,
  options: { teams?: number; draftType?: string } = {},
): DraftSnapshot {
  return {
    context: {
      roster: { slots, reserveSlots: 0, positionLimits: {} },
      settings: { teams: options.teams ?? 10, draftType: options.draftType ?? "snake" },
    },
  } as unknown as DraftSnapshot;
}

function entry(
  name: string,
  position: Position | null,
  more: Partial<RosterEntry> = {},
): RosterEntry {
  return {
    auctionAmount: null,
    isKeeper: false,
    pickNo: null,
    player: { name, position },
    ...more,
  } as unknown as RosterEntry;
}

function team(entries: RosterEntry[], openSlots: Record<string, number>): TeamState {
  return { entries, openSlots } as unknown as TeamState;
}

/** The slots a sheet shows as open, by the label it gives them, and the bench spots. */
function openOf(sheet: ReturnType<typeof teamSheet>): Record<string, number> {
  const open: Record<string, number> = {};
  for (const row of sheet.rows) {
    if (row.name === null) open[row.slot] = (open[row.slot] ?? 0) + 1;
  }
  if (sheet.benchOpen > 0) open[slotName("BN")] = sheet.benchOpen;
  return open;
}

const named = (slots: Record<string, number>): Record<string, number> =>
  Object.fromEntries(Object.entries(slots).map(([slot, n]) => [slotName(slot), n]));

describe("teamSheet over a recorded 10 x 15 draft", () => {
  it.each(Object.keys(recorded.lineups))(
    "leaves the slots open that the server does, after every pick, for every team (%s)",
    (name) => {
      const lineup = recorded.lineups[name]!;
      const snap = snapshot(lineup.slots, { teams: recorded.teams });
      const held = new Map<number, RosterEntry[]>();
      const open = new Map<number, Record<string, number>>();
      for (let t = 1; t <= recorded.teams; t += 1) {
        held.set(t, []);
        open.set(t, { ...lineup.slots });
      }
      let checked = 0;
      recorded.picks.forEach((pick, index) => {
        held.get(pick.team)!.push(entry(pick.name, pick.position, { pickNo: pick.pickNo }));
        open.set(pick.team, lineup.openAfterPick[index]!);
        for (let t = 1; t <= recorded.teams; t += 1) {
          const server = open.get(t)!;
          const sheet = teamSheet(snap, team(held.get(t)!, server));
          expect(sheet.byPosition, `team ${t} after pick ${pick.pickNo}`).toBe(false);
          expect(openOf(sheet), `team ${t} after pick ${pick.pickNo}`).toEqual(named(server));
          checked += 1;
        }
      });
      expect(checked).toBe(recorded.picks.length * recorded.teams);
    },
  );

  it("shows every player once, and counts the team", () => {
    const lineup = recorded.lineups.standard!;
    const snap = snapshot(lineup.slots, { teams: recorded.teams });
    const mine = recorded.picks.filter((p) => p.team === 3);
    const entries = mine.map((p) => entry(p.name, p.position, { pickNo: p.pickNo }));
    const sheet = teamSheet(
      snap,
      team(entries, lineup.openAfterPick[recorded.picks.indexOf(mine.at(-1)!)]!),
    );
    const shown = [...sheet.rows, ...sheet.bench].filter((row) => row.name !== null);
    expect(shown.map((row) => row.name).sort()).toEqual(mine.map((p) => p.name).sort());
    expect(sheet.summary).toBe(`My team: ${mine.length} of 15`);
  });
});

describe("teamSheet", () => {
  const standard = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 2, K: 1, DEF: 1, BN: 5 };

  it("is all open for an empty team", () => {
    const sheet = teamSheet(snapshot(standard), team([], standard));
    expect(sheet.summary).toBe("My team: 0 of 15");
    expect(sheet.rows.map((r) => [r.slot, r.name])).toEqual([
      ["QB", null],
      ["RB", null],
      ["RB", null],
      ["WR", null],
      ["WR", null],
      ["TE", null],
      ["FLEX", null],
      ["FLEX", null],
      ["K", null],
      ["DEF", null],
    ]);
    expect(sheet.bench).toEqual([]);
    expect(sheet.benchOpen).toBe(5);
    expect(sheet.byPosition).toBe(false);
  });

  it("fills a position's own slots first, in pick order, then the flex slots", () => {
    const entries = [
      entry("Back One", "RB", { pickNo: 3 }),
      entry("Back Two", "RB", { pickNo: 18 }),
      entry("Back Three", "RB", { pickNo: 23 }),
      entry("Wide One", "WR", { pickNo: 38 }),
    ];
    const open = { QB: 1, WR: 1, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 5 };
    const sheet = teamSheet(snapshot(standard), team(entries, open));
    expect(sheet.rows.map((r) => [r.slot, r.name, r.pick])).toEqual([
      ["QB", null, null],
      ["RB", "Back One", "1.03"],
      ["RB", "Back Two", "2.08"],
      ["WR", "Wide One", "4.08"],
      ["WR", null, null],
      ["TE", null, null],
      ["FLEX", "Back Three", "3.03"],
      ["FLEX", null, null],
      ["K", null, null],
      ["DEF", null, null],
    ]);
    // A flex player says what he is.
    expect(sheet.rows.find((r) => r.name === "Back Three")?.position).toBe("RB");
  });

  it("puts a second quarterback in the superflex slot, narrowest slot first", () => {
    const slots = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPER_FLEX: 1, K: 1, DEF: 1, BN: 5 };
    const entries = [entry("Q1", "QB"), entry("Q2", "QB"), entry("Q3", "QB"), entry("R1", "RB")];
    const open = { RB: 1, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 4 };
    const sheet = teamSheet(snapshot(slots), team(entries, open));
    expect(sheet.rows.filter((r) => r.name !== null).map((r) => [r.slot, r.name])).toEqual([
      ["QB", "Q1"],
      ["RB", "R1"],
      ["SUPERFLEX", "Q2"],
    ]);
    expect(sheet.bench.map((r) => r.name)).toEqual(["Q3"]);
    expect(sheet.benchOpen).toBe(4);
  });

  it("puts more backs than slots on the bench, and says what is open on it", () => {
    const backs = ["A", "B", "C", "D", "E"].map((n, i) =>
      entry(`Back ${n}`, "RB", { pickNo: i + 1 }),
    );
    const open = { QB: 1, WR: 2, TE: 1, K: 1, DEF: 1, BN: 4 };
    const sheet = teamSheet(snapshot(standard), team(backs, open));
    expect(sheet.rows.filter((r) => r.name !== null).map((r) => r.name)).toEqual([
      "Back A",
      "Back B",
      "Back C",
      "Back D",
    ]);
    expect(sheet.bench.map((r) => [r.slot, r.name])).toEqual([["bench", "Back E"]]);
    expect(sheet.benchOpen).toBe(4);
  });

  it("marks a keeper, and gives an auction player's price", () => {
    const entries = [
      entry("Kept Back", "RB", { isKeeper: true, pickNo: 12 }),
      entry("Kept Without A Pick", "WR", { isKeeper: true }),
      entry("Drafted", "QB", { pickNo: 1 }),
    ];
    const open = { RB: 1, WR: 1, TE: 1, FLEX: 2, K: 1, DEF: 1, BN: 5 };
    const sheet = teamSheet(snapshot(standard), team(entries, open));
    expect(sheet.rows.filter((r) => r.name !== null).map((r) => [r.name, r.pick])).toEqual([
      ["Drafted", "1.01"],
      ["Kept Back", "keeper"],
      ["Kept Without A Pick", "keeper"],
    ]);
    const bought = [
      entry("Star", "RB", { auctionAmount: 61, pickNo: 4 }),
      entry("Cheap", "WR", { auctionAmount: 1, pickNo: 9 }),
      entry("No Price", "TE", { auctionAmount: null, pickNo: 30 }),
    ];
    const auction = snapshot(standard, { draftType: "auction" });
    const sheetA = teamSheet(
      auction,
      team(bought, { QB: 1, RB: 1, WR: 1, FLEX: 2, K: 1, DEF: 1, BN: 5 }),
    );
    expect(sheetA.rows.filter((r) => r.name !== null).map((r) => [r.name, r.pick])).toEqual([
      ["Star", "$61"],
      ["Cheap", "$1"],
      ["No Price", "3.10"],
    ]);
  });

  it("has no K or DEF row in a league without them", () => {
    const slots = { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, BN: 6 };
    const sheet = teamSheet(snapshot(slots), team([], slots));
    expect(sheet.rows.map((r) => r.slot)).not.toContain("K");
    expect(sheet.rows.map((r) => r.slot)).not.toContain("DEF");
    expect(sheet.summary).toBe("My team: 0 of 14");
  });

  it("counts players who fit no slot as bench players, never drops one", () => {
    const slots = { QB: 1, BN: 1 };
    const entries = [entry("Q1", "QB"), entry("Q2", "QB"), entry("Q3", "QB")];
    const sheet = teamSheet(snapshot(slots), team(entries, {}));
    expect(sheet.byPosition).toBe(false);
    expect([...sheet.rows, ...sheet.bench].filter((r) => r.name !== null)).toHaveLength(3);
  });

  it("lists the players by position when its slots differ from the server's", () => {
    const entries = [
      entry("Back", "RB", { pickNo: 1 }),
      entry("Wide", "WR", { pickNo: 2 }),
      entry("Back Two", "RB", { pickNo: 3 }),
      entry("Mystery", null, { pickNo: 4 }),
      entry("Kicker", "K", { pickNo: 5 }),
    ];
    // The server says the RB slots are both still open: its counts win.
    const sheet = teamSheet(snapshot(standard), team(entries, { QB: 1, RB: 2, BN: 5 }));
    expect(sheet.byPosition).toBe(true);
    expect(sheet.rows.map((r) => [r.slot, r.name])).toEqual([
      ["RB", "Back"],
      ["RB", "Back Two"],
      ["WR", "Wide"],
      ["K", "Kicker"],
      ["?", "Mystery"],
    ]);
    expect(sheet.bench).toEqual([]);
    expect(sheet.summary).toBe("My team: 5 of 15");
  });

  it("falls back when the client leaves a slot open that the server does not report, and the reverse", () => {
    const slots = { QB: 1, BN: 1 };
    const drafted = [entry("Q1", "QB", { pickNo: 1 })];
    // Nobody is in the QB slot here, but the server reports only the bench open.
    expect(teamSheet(snapshot(slots), team([], { BN: 1 })).byPosition).toBe(true);
    // The QB slot is filled here, but the server still reports it open.
    expect(teamSheet(snapshot(slots), team(drafted, { QB: 1, BN: 1 })).byPosition).toBe(true);
    // And they agree: no fall back.
    expect(teamSheet(snapshot(slots), team(drafted, { BN: 1 })).byPosition).toBe(false);
  });

  it("copes with a team the board does not list and a slot it does not know", () => {
    const none = teamSheet(snapshot(standard), undefined);
    expect(none.byPosition).toBe(false);
    expect(none.summary).toBe("My team: 0 of 15");
    const odd = teamSheet(
      snapshot({ QB: 1, ZZZ: 1, BN: 1 }),
      team([entry("Q", "QB")], { ZZZ: 1, BN: 1 }),
    );
    expect(odd.byPosition).toBe(false);
    expect(odd.rows.map((r) => r.slot)).toEqual(["QB", "ZZZ"]);
  });
});

describe("a quarterback who came late in a superflex league (#1694)", () => {
  const SLOTS = { QB: 1, RB: 2, FLEX: 1, SUPER_FLEX: 1, BN: 3 };
  const picked = (...names: string[]): RosterEntry[] =>
    names.map((name, at) => entry(name, name.startsWith("Q") ? "QB" : "RB", { pickNo: at + 1 }));
  const seated = (sheet: ReturnType<typeof teamSheet>, slot: string): (string | null)[] =>
    sheet.rows.filter((row) => row.slot === slot).map((row) => row.name);

  it("shows him at superflex, and the runner who was there on the bench", () => {
    const mine = picked("R1", "R2", "R3", "R4", "Q1", "Q2");
    const sheet = teamSheet(snapshot(SLOTS), team(mine, { BN: 2 }));
    expect(seated(sheet, "QB")).toEqual(["Q1"]);
    expect(seated(sheet, "SUPERFLEX")).toEqual(["Q2"]);
    expect(sheet.bench.map((row) => row.name)).toEqual(["R4"]);
    expect([sheet.benchOpen, sheet.byPosition]).toEqual([2, false]);
  });

  it("changes nothing with one quarterback", () => {
    const sheet = teamSheet(snapshot(SLOTS), team(picked("R1", "R2", "R3", "R4", "Q1"), { BN: 3 }));
    expect(seated(sheet, "SUPERFLEX")).toEqual(["R4"]);
  });

  it("fills two superflex spots", () => {
    const slots = { QB: 1, RB: 1, SUPER_FLEX: 2, BN: 3 };
    const mine = picked("R1", "R2", "R3", "Q1", "Q2", "Q3");
    const sheet = teamSheet(snapshot(slots), team(mine, { BN: 1 }));
    expect(seated(sheet, "SUPERFLEX")).toEqual(["Q2", "Q3"]);
    expect(sheet.bench.map((row) => row.name)).toEqual(["R2", "R3"]);
  });

  it("takes the one who cost most in an auction", () => {
    const mine = picked("R1", "R2", "R3", "R4", "Q1", "Q2", "Q3").map((one, at) => ({
      ...one,
      auctionAmount: [1, 1, 1, 1, 9, 3, 20][at]!,
    }));
    const sheet = teamSheet(snapshot(SLOTS, { draftType: "auction" }), team(mine, { BN: 1 }));
    expect(seated(sheet, "SUPERFLEX")).toEqual(["Q3"]);
    expect(sheet.bench.map((row) => row.name)).toEqual(["R4", "Q2"]);
  });

  it("puts a dearer quarterback over a cheaper one at superflex", () => {
    const mine = picked("Q1", "Q2", "Q3").map((one, at) => ({
      ...one,
      auctionAmount: [20, 13, 17][at]!,
    }));
    const sheet = teamSheet(
      snapshot(SLOTS, { draftType: "auction" }),
      team(mine, { RB: 2, FLEX: 1, BN: 2 }),
    );
    expect(seated(sheet, "SUPERFLEX")).toEqual(["Q3"]);
    expect(sheet.bench.map((row) => row.name)).toEqual(["Q2"]);
  });

  it("lets no quarterback sit while a runner holds the second superflex spot", () => {
    const slots = { QB: 1, RB: 1, SUPER_FLEX: 2, BN: 3 };
    const mine = picked("Q1", "Q2", "R1", "R2", "Q3").map((one, at) => ({
      ...one,
      auctionAmount: [30, 5, 20, 10, 40][at]!,
    }));
    const sheet = teamSheet(snapshot(slots, { draftType: "auction" }), team(mine, { BN: 2 }));
    expect(seated(sheet, "SUPERFLEX").sort()).toEqual(["Q2", "Q3"]);
    expect(sheet.bench.map((row) => row.name)).toEqual(["R2"]);
  });

  it("changes nothing with two quarterback spots and no superflex", () => {
    const sheet = teamSheet(
      snapshot({ QB: 2, RB: 1, BN: 2 }),
      team(picked("R1", "R2", "Q1", "Q2", "Q3"), {}),
    );
    expect(seated(sheet, "QB")).toEqual(["Q1", "Q2"]);
    expect(sheet.bench.map((row) => row.name)).toEqual(["R2", "Q3"]);
  });
});
