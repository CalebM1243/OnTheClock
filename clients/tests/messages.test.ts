import { describe, expect, it } from "vitest";

import { MAX_MESSAGE_CHARS, encodeHello, parseMessage } from "../src/core/messages";
import { demoDraftReport, demoDynasty, demoMessages } from "../src/demo/scenario";
import { demo } from "./helpers";

const [live, availability, advice] = demoMessages(demo());

function broken(message: unknown, change: (copy: any) => void): string {
  const copy = structuredClone(message);
  change(copy);
  return JSON.stringify(copy);
}

describe("parseMessage", () => {
  it("never throws, whatever arrives", () => {
    for (const junk of [
      undefined,
      null,
      5,
      new ArrayBuffer(4),
      "",
      "{",
      "[]",
      "null",
      '"live"',
      "{}",
      '{"type":5}',
    ]) {
      const result = parseMessage(junk);
      expect(result.ok).toBe(false);
    }
  });

  it("names a type it does not know, so a newer server's message can be passed over", () => {
    expect(parseMessage('{"type":"somethingNew","x":1}')).toEqual({
      ok: false,
      unknownType: "somethingNew",
    });
    const long = parseMessage(JSON.stringify({ type: "x".repeat(500) }));
    expect(!long.ok && long.unknownType?.length).toBe(40);
  });

  it("refuses a message too large to be ours", () => {
    const result = parseMessage(" ".repeat(MAX_MESSAGE_CHARS + 1));
    expect(result).toEqual({ ok: false, problem: "message too large" });
  });

  it("reads who is up for bids in an auction, and refuses a block that doesn't read right", () => {
    const block = {
      platformId: "4034",
      playerKey: "sleeper:4034",
      bid: 3,
      bidderSlot: 1,
      nominatorSlot: null,
      endsAt: "2026-12-13T00:12:48.330089Z",
    };
    const message = { type: "block", block, at: null, sentAt: "2026-12-13T00:12:20.1Z" };
    expect(parseMessage(JSON.stringify(message))).toEqual({ ok: true, message });
    expect(parseMessage(JSON.stringify({ ...message, block: null })).ok).toBe(true);
    // The word on whose turn it is to nominate: there or not (an older server), a slot.
    const choosing = { ...message, block: null, nominatingSlot: 4 };
    expect(parseMessage(JSON.stringify(choosing))).toEqual({ ok: true, message: choosing });
    expect(parseMessage(JSON.stringify({ ...choosing, nominatingSlot: null })).ok).toBe(true);
    expect(parseMessage(JSON.stringify({ ...choosing, nominatingSlot: "4" })).ok).toBe(false);
    for (const wrong of [
      { block: { ...block, bid: -1 } },
      { block: { ...block, bid: "3" } },
      { block: { ...block, platformId: 4034 } },
      { block: { ...block, bidderSlot: 1.5 } },
      { block: { ...block, endsAt: "soon" } },
      { block: [] },
      { at: 12 },
      { sentAt: null },
      { sentAt: "x".repeat(41) },
    ]) {
      const result = parseMessage(JSON.stringify({ ...message, ...wrong }));
      expect(result.ok, JSON.stringify(wrong)).toBe(false);
    }
  });

  it("reads the refusals", () => {
    expect(parseMessage('{"type":"unavailable","detail":"an auction"}').ok).toBe(true);
    expect(parseMessage('{"type":"adviceUnavailable","detail":"no projections"}').ok).toBe(true);
    expect(parseMessage('{"type":"unavailable"}').ok).toBe(false);
    expect(parseMessage('{"type":"busy","detail":"Busy right now"}').ok).toBe(true);
    expect(parseMessage('{"type":"busy"}').ok).toBe(false);
  });

  it.each([
    ["no snapshot", (m: any) => delete m.snapshot],
    ["a hints flag that is not true or false", (m: any) => (m.takesHints = "yes")],
    ["a feed it does not know", (m: any) => (m.feed = "paused")],
    ["picks that are not a list", (m: any) => (m.snapshot.picks = {})],
    ["a pick without a player", (m: any) => (m.snapshot.picks[0].player = null)],
    ["a pick whose player has no name", (m: any) => delete m.snapshot.picks[3].player.name],
    ["teams that are not objects", (m: any) => (m.snapshot.teams = [1, 2])],
    ["no settings", (m: any) => (m.snapshot.context.settings = null)],
    ["zero teams", (m: any) => (m.snapshot.context.settings.teams = 0)],
    ["a slot map with a number in it", (m: any) => (m.snapshot.context.slotToManagerId["3"] = 7)],
    ["a version that is not a count", (m: any) => (m.snapshot.version = -1)],
    ["a turn without a manager", (m: any) => delete m.snapshot.turns[0].managerId],
    ["a pick on the clock that is a string", (m: any) => (m.snapshot.onTheClock = "m1")],
    ["a manager whose name is a number", (m: any) => (m.snapshot.context.managers[0].teamName = 5)],
    [
      "a roster entry without a player",
      (m: any) => (m.snapshot.teams[0].entries[0].player = undefined),
    ],
  ])("refuses a board with %s", (_name, change) => {
    const result = parseMessage(broken(live, change));
    expect(result.ok).toBe(false);
    expect(!result.ok && result.unknownType === undefined && result.problem).toMatch(
      /^bad live message: /,
    );
  });

  it.each([
    ["no report", (m: any) => delete m.report],
    ["players that are not a list", (m: any) => (m.report.players = null)],
    ["a chance over 1", (m: any) => (m.report.players[0].pNext = 1.5)],
    ["a chance that is not a number", (m: any) => (m.report.players[2].pFollowing = "high")],
    ["an opponent without an id", (m: any) => delete m.report.opponents[0].managerId],
    ["history notes that are not text", (m: any) => (m.report.history = { notes: [1] })],
    [
      "a likely pick without a name",
      (m: any) => (m.report.currentPickLikely = [{ playerId: "p", probability: 0.2 }]),
    ],
    ["upcoming picks that are not a list", (m: any) => (m.report.upcomingPicks = {})],
    [
      "an upcoming pick without a team slot",
      (m: any) => (m.report.upcomingPicks = [{ pickNo: 1, managerId: "m1", likely: [] }]),
    ],
    [
      "an upcoming pick whose likeliest has a chance over 1",
      (m: any) =>
        (m.report.upcomingPicks = [
          {
            pickNo: 1,
            managerId: "m1",
            teamSlot: 1,
            likely: [{ playerId: "p", name: "P", position: null, nflTeam: null, probability: 2 }],
          },
        ]),
    ],
    ["a player whose NFL team is a number", (m: any) => (m.report.players[0].nflTeam = 7)],
  ])("refuses predictions with %s", (_name, change) => {
    expect(parseMessage(broken(availability, change)).ok).toBe(false);
  });

  it.each([
    ["no advice", (m: any) => delete m.advice],
    ["no inner advice", (m: any) => (m.advice.advice = [])],
    ["options that are not a list", (m: any) => (m.advice.advice.options = "none")],
    ["an option without a score", (m: any) => delete m.advice.advice.options[0].score],
    ["a score that is not finite", (m: any) => (m.advice.advice.options[0].teamValue = null)],
    ["research that is a string", (m: any) => (m.research = "yes")],
    ["no projections", (m: any) => (m.projections = null)],
    ["open slots that are not text", (m: any) => (m.advice.advice.openSlots = [1])],
    ["findings that are not a list", (m: any) => (m.advice.advice.options[0].findings = "x")],
    [
      "a finding without a summary",
      (m: any) => delete m.advice.advice.options[0].findings[0].summary,
    ],
    [
      "a finding whose links are not text",
      (m: any) => (m.advice.advice.options[0].findings[0].links = [{ href: "x" }]),
    ],
    [
      "a finding sure beyond certain",
      (m: any) => (m.advice.advice.options[0].findings[0].confidence = 3),
    ],
    ["an NFL team that is a number", (m: any) => (m.advice.advice.options[0].nflTeam = 1)],
  ])("refuses advice with %s", (_name, change) => {
    expect(parseMessage(broken(advice, change)).ok).toBe(false);
  });

  it("says how many more problems there were", () => {
    const result = parseMessage(
      broken(live, (m) => (m.snapshot.picks = m.snapshot.picks.map(() => ({})))),
    );
    expect(!result.ok && result.unknownType === undefined && result.problem).toMatch(
      /\(\+\d+ more\)$/,
    );
  });

  it("reads a server from before findings, upcoming picks, teams and pick times", () => {
    const older = (message: unknown, change: (copy: any) => void) =>
      parseMessage(broken(message, change)).ok;
    expect(
      older(advice, (m) => {
        for (const option of m.advice.advice.options) {
          delete option.findings;
          delete option.nflTeam;
        }
      }),
    ).toBe(true);
    expect(
      older(availability, (m) => {
        delete m.report.upcomingPicks;
        for (const player of m.report.players) delete player.nflTeam;
      }),
    ).toBe(true);
    expect(older(live, (m) => m.snapshot.picks.forEach((pick: any) => delete pick.pickedAt))).toBe(
      true,
    );
  });

  it.each([
    [
      "no list of players without a projection",
      (m: any) => delete m.advice.rosterWithoutProjection,
    ],
    [
      "players without a projection that are not names",
      (m: any) => (m.advice.rosterWithoutProjection = [3]),
    ],
    ["no projections", (m: any) => delete m.projections],
    ["a dynasty view without players", (m: any) => delete m.dynasty.players],
    [
      "a dynasty player whose seasons are not numbers",
      (m: any) => (m.dynasty.players[0].seasons = "210"),
    ],
    ["a dynasty player without an id", (m: any) => delete m.dynasty.players[0].playerId],
    ["a dynasty view that is not an object", (m: any) => (m.dynasty = [])],
  ])("refuses advice with %s (the panel reads it)", (_name, change) => {
    const result = parseMessage(broken(demoDynasty(advice, "startup"), change));
    expect(result.ok).toBe(false);
  });

  it("reads dynasty advice, and advice from a server from before dynasty drafts", () => {
    expect(parseMessage(JSON.stringify(demoDynasty(advice as never, "rookie"))).ok).toBe(true);
    expect(parseMessage(broken(advice, (m) => delete m.dynasty)).ok).toBe(true);
  });

  it("refuses a draft report without its projections (the panel notes them)", () => {
    expect(parseMessage(JSON.stringify(demoDraftReport())).ok).toBe(true);
    expect(parseMessage(broken(demoDraftReport(), (m) => delete m.projections)).ok).toBe(false);
    expect(parseMessage(broken(demoDraftReport(), (m) => (m.projections = 1))).ok).toBe(false);
  });

  it("accepts research that is used", () => {
    const text = broken(
      advice,
      (m) =>
        (m.research = { used: true, findings: 4, players: 2, newest: "2027-08-20", reason: null }),
    );
    expect(parseMessage(text).ok).toBe(true);
  });
});

describe("parseMessage: what a draft night sends", () => {
  it.each(["following", "finished", "stopped"])("takes a board whose feed is %s", (feed) => {
    expect(parseMessage(JSON.stringify({ ...live, feed })).ok).toBe(true);
  });

  it.each([1, 64])("takes a moved feed for column %i", (slot) => {
    const moved = { type: "moved", draftId: `espn-${"0a".repeat(16)}`, slot };
    expect(parseMessage(JSON.stringify(moved)).ok).toBe(true);
  });
});

describe("encodeHello", () => {
  it("writes what the server reads", () => {
    expect(
      JSON.parse(encodeHello({ token: "t", slot: 3, top: 150, advice: true, adviceTop: 30 })),
    ).toEqual({
      token: "t",
      slot: 3,
      top: 150,
      advice: true,
      adviceTop: 30,
    });
    expect(encodeHello({})).toBe("{}");
    expect(encodeHello({ token: "", slot: 1, adviceTop: 9 })).toBe('{"slot":1}');
    expect(encodeHello({ slot: 2, advice: true })).toBe('{"slot":2,"advice":true}');
  });

  it.each([
    [{ slot: 0 }],
    [{ slot: 65 }],
    [{ slot: 1.5 }],
    [{ top: 0 }],
    [{ top: 1001 }],
    [{ advice: true }],
    [{ slot: 1, advice: true, adviceTop: 201 }],
    [{ slot: 1, advice: true, adviceTop: 0 }],
    [{ token: "x".repeat(2100) }],
  ])("refuses %j before the server has to", (hello) => {
    expect(() => encodeHello(hello)).toThrow(RangeError);
  });
});
