import { describe, expect, it } from "vitest";

import {
  SKIP,
  UNLISTED,
  planPicks,
  readPicks,
  type Listed,
  type Open,
} from "../src/practice/paste-picks";

const player = (
  playerId: string,
  name: string,
  position: string,
  nflTeam: string,
  taken = false,
): Listed => ({ playerId, name, position, nflTeam, taken });

const PLAYERS: readonly Listed[] = [
  player("1", "Justin Jefferson", "WR", "MIN"),
  player("2", "Van Jefferson", "WR", "TEN"),
  player("3", "Bijan Robinson", "RB", "ATL"),
  player("4", "Brian Robinson Jr.", "RB", "WAS"),
  player("5", "Ja'Marr Chase", "WR", "CIN"),
  player("6", "San Francisco 49ers", "DEF", "SF"),
  player("7", "Josh Allen", "QB", "BUF"),
  player("8", "Josh Allen", "LB", "JAX"),
];

const ids = (text: string): (string | null)[] =>
  readPicks(text, PLAYERS, 10).lines.map((l) =>
    l.maybe.length === 1 ? l.maybe[0]!.playerId : null,
  );

const open = (from: number, count: number): Open[] =>
  Array.from({ length: count }, (_, i) => ({
    pickNo: from + i,
    round: Math.ceil((from + i) / 10),
    roundPick: ((from + i - 1) % 10) + 1,
    team: `Team ${i + 1}`,
    isYou: false,
  }));

describe("reading a pasted list", () => {
  it.each([
    ["a bare name", "Justin Jefferson", "1"],
    ["a place and club", "4.07 Justin Jefferson, WR, MIN", "1"],
    ["a number and no commas", "12. Bijan Robinson RB ATL", "3"],
    ["a team before", "Team Kneel - Ja'Marr Chase", "5"],
    ["a team after", "Ja'Marr Chase\tTeam Kneel", "5"],
    ["a short name with a club", "J. Jefferson (WR - MIN)", "1"],
    ["a short name and position", "B. Robinson, RB, WAS", "4"],
    ["a suffix left off", "Brian Robinson", "4"],
    ["a defense's nickname", "49ers DEF", "6"],
    ["two of one name, by position", "Josh Allen QB", "7"],
  ])("reads %s", (_, line, id) => {
    expect(ids(line)).toEqual([id]);
  });

  it("asks when two players fit", () => {
    const [line] = readPicks("Josh Allen", PLAYERS, 10).lines;
    expect(line?.maybe.map((p) => p.playerId)).toEqual(["7", "8"]);
  });

  it("drops and counts lines with no player, and keeps a name nobody has", () => {
    const read = readPicks("Round 1\nOn the clock: Team 4\n\nJoe Nobody RB\n", PLAYERS, 10);
    expect(read.dropped).toBe(2);
    expect(read.lines.map((l) => [l.line, l.maybe.length])).toEqual([["Joe Nobody RB", 0]]);
  });

  it("reads a sheet with a header", () => {
    const text = "Pick,Player,Pos,Team\n1,Bijan Robinson,RB,ATL\n2,Josh Allen,QB,BUF";
    const read = readPicks(text, PLAYERS, 10);
    expect(read.lines.map((l) => [l.number, l.maybe[0]?.playerId])).toEqual([
      [1, "3"],
      [2, "7"],
    ]);
  });

  it("gets through 300 lines of rubbish quickly", () => {
    const rubbish = Array.from({ length: 300 }, (_, i) => `zz qq ${"x".repeat(150)} ${i}`);
    const start = performance.now();
    readPicks(rubbish.join("\n"), PLAYERS, 10);
    expect(performance.now() - start).toBeLessThan(100);
  });
});

describe("what a paste would do", () => {
  const plan = (text: string, choices = new Map<number, string>(), newest = false, from = 1) =>
    planPicks(readPicks(text, PLAYERS, 10).lines, PLAYERS, open(from, 20), choices, newest);

  it("sorts by pick number, so the newest first works", () => {
    expect(plan("2. Bijan Robinson\n1. Ja'Marr Chase").playerIds).toEqual(["5", "3"]);
  });

  it("turns a list without numbers round when asked", () => {
    expect(plan("Bijan Robinson\nJa'Marr Chase", new Map(), true).playerIds).toEqual(["5", "3"]);
  });

  it("marks a gap and fills it with someone not on the list", () => {
    const made = plan("1. Bijan Robinson\n3. Ja'Marr Chase");
    expect(made.playerIds).toEqual(["3", UNLISTED, "5"]);
    expect(made.rows[1]?.note).toBe("Missing from your list");
  });

  it("skips picks already made and players taken twice", () => {
    const made = plan("4. Bijan Robinson\n5. Ja'Marr Chase\n6. Ja'Marr Chase", new Map(), false, 5);
    expect(made.playerIds).toEqual(["5"]);
    expect(made.rows.map((r) => r.note)).toEqual([
      "That pick is already made",
      null,
      "Twice in your list",
    ]);
  });

  it("skips a player who is on the board", () => {
    const players = PLAYERS.map((p) => (p.playerId === "3" ? { ...p, taken: true } : p));
    const read = readPicks("Bijan Robinson\nJa'Marr Chase", players, 10);
    const made = planPicks(read.lines, players, open(2, 5), new Map(), false);
    expect(made.playerIds).toEqual(["5"]);
    expect(made.rows[0]?.note).toBe("Already on the board");
  });

  it("waits for who a name is, and takes the answer", () => {
    expect(plan("Josh Allen").unsaid).toBe(1);
    expect(plan("Josh Allen", new Map([[0, "7"]]))).toMatchObject({ unsaid: 0, playerIds: ["7"] });
    expect(plan("Josh Allen", new Map([[0, SKIP]]))).toMatchObject({ unsaid: 0, playerIds: [] });
  });
});
