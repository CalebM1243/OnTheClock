// The nightly ESPN mock draft test's checks (tests/espn-live/checks.mjs): each one
// passes on a matching board and fails, with a line that says what broke, on the
// breakages it is there to catch.
import { describe, expect, it } from "vitest";

import {
  clockWording,
  compareBoards,
  lagReport,
  namesMatch,
  rosterProblems,
  roomsToTry,
  sameName,
  scrub,
  secretForms,
  signedOut,
  turnProblems,
  verdict,
} from "./espn-live/checks.mjs";

const espn = [
  { pickNo: 1, name: "Bijan Robinson" },
  { pickNo: 2, name: "Ja'Marr Chase" },
  { pickNo: 3, name: "Marvin Harrison Jr." },
  { pickNo: 4, name: "Bears D/ST" },
];
const ours = [
  { pickNo: 1, name: "Bijan Robinson", position: "RB" },
  { pickNo: 2, name: "JaMarr Chase", position: "WR" },
  { pickNo: 3, name: "Marvin Harrison", position: "WR" },
  { pickNo: 4, name: "Chicago Bears", position: "DEF" },
];

describe("names", () => {
  it("agree across accents, punctuation, suffixes and defenses", () => {
    expect(sameName("Amon-Ra St. Brown")).toBe("amonra st brown");
    expect(sameName("Kenneth Walker III")).toBe("kenneth walker");
    expect(namesMatch("Andrés Borregales", "Andres Borregales")).toBe(true);
    expect(namesMatch("Bears D/ST", "Bears", "DEF")).toBe(true);
    expect(namesMatch("49ers D/ST", "San Francisco 49ers", "DEF")).toBe(true);
    expect(namesMatch("Bears D/ST", "Chicago Bears", "DEF")).toBe(true);
    expect(namesMatch("Bears D/ST", "Detroit Lions", "DEF")).toBe(false);
    expect(namesMatch("Josh Allen", "Josh Jacobs", "RB")).toBe(false);
  });
});

describe("compareBoards", () => {
  it("finds nothing wrong with the same board", () => {
    expect(compareBoards(espn, ours)).toEqual([]);
  });

  it("names a pick our board missed, a wrong player and a phantom pick", () => {
    const broken = [
      { pickNo: 1, name: "Bijan Robinson" },
      { pickNo: 2, name: "Puka Nacua" },
      { pickNo: 4, name: "Chicago Bears", position: "DEF" },
      { pickNo: 9, name: "Someone Later" },
    ];
    const withPhantom = [...broken, { pickNo: 3, name: "X" }].filter((p) => p.pickNo !== 3);
    const problems = compareBoards(espn, [...withPhantom, { pickNo: 0, name: "Phantom" }]);
    expect(problems).toEqual([
      "Board: pick 2 is Ja'Marr Chase on ESPN but Puka Nacua on our board.",
      "Board: pick 3 (Marvin Harrison Jr.) is on ESPN's page but not on our board.",
      "Board: our board has pick 0 (Phantom), which ESPN's page doesn't.",
    ]);
  });

  it("an empty board (the parser broke) fails on every pick, capped", () => {
    const problems = compareBoards(espn, [], 2);
    expect(problems).toHaveLength(3);
    expect(problems[2]).toBe("Board: and 2 more differences.");
    expect(problems.every((p) => p.startsWith("Board:"))).toBe(true);
  });
});

describe("lagReport", () => {
  const shown = new Map([
    [1, 1000],
    [2, 5000],
    [3, 9000],
  ]);

  it("passes when every pick came quickly", () => {
    const got = new Map([
      [1, 1500],
      [2, 5300],
      [3, 12_000],
    ]);
    expect(lagReport(shown, got, 20_000)).toEqual({
      problems: [],
      worstSeconds: 3,
      medianSeconds: 0.5,
    });
  });

  it("fails on a late pick and on one that never came", () => {
    const late = lagReport(
      shown,
      new Map([
        [1, 1500],
        [2, 30_000],
        [3, 9100],
      ]),
      40_000,
    );
    expect(late.problems).toEqual([
      "Lag: pick 2 reached our server 25 s after ESPN showed it (limit 20 s; 1 picks over).",
    ]);
    const never = lagReport(shown, new Map([[1, 1500]]), 40_000);
    expect(never.problems[0]).toBe(
      "Lag: pick 2 never reached our server (2 picks late or missing).",
    );
    expect(never.worstSeconds).toBe(35);
  });

  it("is quiet with nothing seen", () => {
    expect(lagReport(new Map(), new Map(), 0)).toEqual({
      problems: [],
      worstSeconds: 0,
      medianSeconds: 0,
    });
  });
});

describe("turnProblems", () => {
  it("passes when the panel said so and gave advice", () => {
    const turns = [{ pickNo: 4, said: "You're on the clock", best: "Puka Nacua" }];
    expect(turnProblems(turns, 1)).toEqual([]);
  });

  it("fails when the panel missed our turns, or gave no advice", () => {
    expect(turnProblems([], 3)).toEqual([
      "Clock: the panel never said it was our turn (3 turns of ours).",
    ]);
    expect(
      turnProblems(
        [
          { pickNo: 4, said: "Team 4 is picking", best: "Puka Nacua" },
          { pickNo: 13, said: "You're on the clock", best: null },
        ],
        2,
      ),
    ).toEqual([
      'Clock: at our pick 4 the panel did not say "You\'re on the clock" (it said another team is picking; 1 of 2 turns).',
      "Advice: no best pick on the panel at our pick 13 (1 of 2 turns).",
    ]);
    expect(turnProblems([], 0)).toEqual([]);
  });
});

describe("rosterProblems", () => {
  it("passes on the same team and names what differs", () => {
    expect(rosterProblems(["Bijan Robinson", "Bears D/ST"], [ours[0]!, ours[3]!])).toEqual([]);
    expect(rosterProblems(["Bijan Robinson", "Puka Nacua"], [ours[0]!])).toEqual([
      "Roster: ESPN lists 2 players on our team, our board 1; not on ours: Puka Nacua.",
    ]);
    expect(rosterProblems([], [ours[0]!])[0]).toMatch(/^Roster: ESPN's page showed no roster/);
  });
});

describe("scrub", () => {
  it("takes the account's secrets and ids out", () => {
    const text =
      "cookie espn_s2=AEBabc123%2Fxyz; SWID={1A2B3C4D-1111-2222-3333-444455556666} s3cr3t-value";
    expect(scrub(text, ["s3cr3t-value", undefined, "abc"])).toBe(
      "cookie espn_s2=[hidden]; SWID=[hidden] [hidden]",
    );
    expect(scrub("member 1A2B3C4D-1111-2222-3333-444455556666 joined")).toBe("member [id] joined");
  });
});

describe("verdict", () => {
  it("is skipped, failed or ok", () => {
    expect(verdict({ skipped: "no rooms", problems: ["x"] })).toEqual({
      result: "skipped",
      problems: [],
      summary: "Skipped: no rooms",
    });
    expect(verdict({ problems: ["Board: x"] }).result).toBe("failed");
    expect(verdict({ problems: [] })).toEqual({ result: "ok", problems: [], summary: "Passed" });
  });
});

describe("the lobby", () => {
  const room = (name: string, draftType: string, leagueType: string, members: string) => ({
    name,
    draftType,
    leagueType,
    members,
    link: `/football/waitingroom?leagueId=${String(name.length)}`,
  });

  it("tries snake rooms with a seat, smallest and PPR first", () => {
    const rooms = [
      room("Cap", "Salary Cap", "8-Team PPR Standard", "0/8"),
      room("Twelve", "Snake", "12-Team PPR Standard", "0/12"),
      room("Eight std", "Snake", "8-Team Standard", "1/8"),
      room("Eight full", "Snake", "8-Team PPR Standard", "8/8"),
      room("Eight PPR", "Snake", "8-Team PPR Standard", "3/8"),
      room("Odd", "Snake", "8-Team PPR Standard", "soon"),
    ];
    expect(roomsToTry(rooms).map((r) => r.name)).toEqual(["Eight PPR", "Eight std", "Twelve"]);
    expect(roomsToTry([{ ...rooms[1]!, link: "/football/welcome" }])).toEqual([]);
  });

  it("knows the signed-out lobby", () => {
    const out = { ...room("A", "Snake", "8-Team", "0/8"), link: "/football/welcome" };
    expect(signedOut([out, out])).toBe(true);
    expect(signedOut([out, room("B", "Snake", "8-Team", "0/8")])).toBe(false);
    expect(signedOut([])).toBe(false);
  });
});

describe("nothing that leaves the run names a team", () => {
  it("never quotes what the panel said instead of our turn", () => {
    const stranger = "Big Dave's Dynasty";
    const wordings = [
      `${stranger} is picking`,
      "You're up next",
      "You're up in 7 picks",
      "Draft paused",
      "Draft hasn't started",
      "You have no picks left",
      "",
      `Something new from ${stranger}`,
    ];
    for (const said of wordings) {
      const lines = turnProblems([{ pickNo: 4, said, best: null }], 1);
      expect(lines.join(" ")).not.toContain("Big Dave");
      expect(lines[0]).toMatch(/^Clock: at our pick 4 the panel did not say/);
    }
    expect(clockWording("You're up in 7 picks")).toBe("it said we are up in 7 picks");
    expect(clockWording("Draft hasn't started")).toBe('it said "Draft hasn\'t started"');
    expect(clockWording(`${stranger} is picking`)).toBe("it said another team is picking");
  });
});

describe("secretForms", () => {
  it("covers the cookie as given, decoded and encoded", () => {
    const s2 = "AEB%2Fx%2Bq9Z==";
    const forms = secretForms(s2);
    expect(forms).toEqual(expect.arrayContaining([s2, "AEB/x+q9Z==", encodeURIComponent(s2)]));
    for (const form of forms) {
      expect(scrub(`seen ${form} here`, forms)).toBe("seen [hidden] here");
    }
    expect(secretForms("%E0%A4%A")).toEqual(["%E0%A4%A", "%25E0%25A4%25A"]);
    expect(secretForms(undefined)).toEqual([]);
    expect(secretForms("")).toEqual([]);
  });
});
