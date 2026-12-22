// The Sleeper mock draft rehearsal's own checks (tests/sleeper-live/checks.mjs): each
// passes on a good run and fails, with a line that says what broke, on the breakages it
// is there to catch (the rehearsal's OTC_SLEEPER_BREAK runs show the same in a browser).
import { describe, expect, it } from "vitest";

import { compareBoards, lagReport } from "./espn-live/checks.mjs";
import {
  BLOCK_LIMIT_SECONDS,
  blockProblems,
  feedProblems,
  priceProblems,
  SLEEPER_LAG_LIMIT_SECONDS,
  socketProblems,
  truthFromApi,
} from "./sleeper-live/checks.mjs";

describe("socketProblems", () => {
  it("passes when the page tap heard every pick and nomination", () => {
    expect(socketProblems({ picks: 40, blocks: 0 }, { hints: 40, blocks: 0 })).toEqual([]);
    expect(socketProblems({ picks: 30, blocks: 30 }, { hints: 60, blocks: 30 })).toEqual([]);
  });

  it("allows a hint or two lost to picks close together", () => {
    expect(socketProblems({ picks: 40, blocks: 0 }, { hints: 37, blocks: 0 })).toEqual([]);
  });

  it("fails when Sleeper's page socket changed and the tap hears nothing", () => {
    const problems = socketProblems({ picks: 30, blocks: 30 }, { hints: 0, blocks: 0 });
    expect(problems).toHaveLength(2);
    expect(problems[0]).toMatch(/^Socket: .*announced 30 picks.*noticed 0/);
    expect(problems[1]).toMatch(/^Socket: .*30 players up for bids.*passed on 0/);
  });
});

describe("feedProblems", () => {
  const reads = (browser: number, server: number) => ({
    browser: { picks: browser },
    server: { picks: server },
  });

  it("passes when the extension reads Sleeper and the server barely does", () => {
    expect(feedProblems(reads(40, 1), 0.5)).toEqual([]);
    expect(feedProblems(reads(94, 6), 1.2, true)).toEqual([]);
  });

  it("fails when the extension never read Sleeper", () => {
    expect(feedProblems(reads(0, 3), 1)).toEqual([
      "Feed: the extension never read Sleeper's picks, so it fed our server nothing.",
    ]);
  });

  it("fails when the server reads Sleeper itself (the feed isn't reaching it)", () => {
    const [problem] = feedProblems(reads(39, 20), 0.47);
    expect(problem).toMatch(
      /^Feed: our server read Sleeper's picks itself 20 times in 0\.5 min \(at most 5/,
    );
  });
});

describe("blockProblems", () => {
  const lot = (pickNo: number, seconds: number | null, extra = {}) => ({
    pickNo,
    name: `Player ${pickNo}`,
    seconds,
    verdict: seconds === null ? "" : "Bid up to $20",
    ...extra,
  });

  it("passes when every player up for bids was shown quickly, with advice", () => {
    expect(blockProblems([lot(1, 0.1), lot(2, 0.2), lot(3, 1.5)])).toEqual([]);
    expect(blockProblems([])).toEqual([]);
  });

  it("allows a few players the advice has no row for", () => {
    const lots = [lot(1, 0.1), lot(2, 0.1), lot(3, 0.1), lot(4, 0.2, { unnamed: true })];
    expect(blockProblems(lots)).toEqual([]);
  });

  it("fails on a player never shown, a slow card, a card without advice", () => {
    const problems = blockProblems([
      lot(1, null),
      lot(2, BLOCK_LIMIT_SECONDS + 1),
      lot(3, 0.3, { verdict: " " }),
    ]);
    expect(problems).toEqual([
      "Block: the panel never showed Player 1 on the block (1 of 3 players put up).",
      `Block: the panel showed Player 2 on the block ${(BLOCK_LIMIT_SECONDS + 1).toFixed(1)} s after the nomination (limit ${BLOCK_LIMIT_SECONDS} s; 1 of 3).`,
      "Block: no bid advice on the block card for Player 3 (1 of 3).",
    ]);
  });

  it("fails when most cards show no name", () => {
    const lots = [lot(1, 0.1, { unnamed: true }), lot(2, 0.1, { unnamed: true }), lot(3, 0.1)];
    expect(blockProblems(lots)[0]).toMatch(
      /^Block: the panel named only 1 of 3 players put up; 2 showed/,
    );
  });
});

describe("priceProblems", () => {
  it("passes on the same prices and fails on a different one", () => {
    const truth = [
      { pickNo: 1, amount: 62 },
      { pickNo: 2, amount: 1 },
    ];
    expect(priceProblems(truth, truth)).toEqual([]);
    expect(priceProblems(truth, [{ pickNo: 1, amount: 62 }])).toEqual([]);
    expect(
      priceProblems(truth, [
        { pickNo: 1, amount: 26 },
        { pickNo: 2, amount: 1 },
      ]),
    ).toEqual(["Board: pick 1 sold for $62 on Sleeper but $26 on our board (1 prices differ)."]);
  });
});

describe("the ESPN test's board and lag checks, for Sleeper", () => {
  it("name Sleeper in their lines", () => {
    expect(compareBoards([{ pickNo: 1, name: "Jahmyr Gibbs" }], [], 6, "Sleeper")).toEqual([
      "Board: pick 1 (Jahmyr Gibbs) is on Sleeper's page but not on our board.",
    ]);
    const lag = lagReport(
      new Map([[1, 0]]),
      new Map([[1, 9000]]),
      9000,
      SLEEPER_LAG_LIMIT_SECONDS,
      "Sleeper",
    );
    expect(lag.problems[0]).toMatch(/after Sleeper showed it \(limit 6 s; 1 picks over\)/);
  });
});

describe("truthFromApi", () => {
  const pick = {
    pick_no: 1,
    round: 1,
    draft_slot: 1,
    player_id: "2315",
    metadata: { first_name: "Todd", last_name: "Gurley", position: "RB" },
  };

  it("reads Sleeper's board from its API's own answer", () => {
    expect(truthFromApi([pick])).toEqual({
      picks: [{ pickNo: 1, name: "Todd Gurley", position: "RB", slot: 1 }],
      problems: [],
    });
  });

  it("names each field our side reads that Sleeper's answer lost", () => {
    const { player_id: _gone, ...renamed } = pick;
    const changed = { ...renamed, playerId: "2315", metadata: { first_name: "Todd" } };
    expect(truthFromApi([changed])).toEqual({
      picks: [],
      problems: [
        "API: Sleeper's picks no longer carry player_id, metadata.last_name, metadata.position: Sleeper changed its API (the extension and our server read these).",
      ],
    });
  });
});
