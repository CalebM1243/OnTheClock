// @vitest-environment node
/**
 * An odd or missing optional part of a channel message (a page and a server of
 * different versions right after a deploy) costs only that part of the panel: the
 * message is read, the best pick is untouched, and nothing shows "[object Object]",
 * "undefined" or "NaN" (issue 1093). A well-formed message is not changed at all.
 */
import { describe, expect, it } from "vitest";

import { ChannelClient } from "../src/core/channel";
import { parseMessage } from "../src/core/messages";
import { EMPTY_STATE, reduce } from "../src/core/state";
import { AUCTION_UNREADABLE, buildView } from "../src/core/view";
import {
  demoAuctionMessages,
  demoDraftReport,
  demoDynasty,
  demoMessages,
  demoNews,
} from "../src/demo/scenario";
import { FakeSocket, FakeTimers, NOW, demo } from "./helpers";

const D = demo({ picksMade: 30 });
const snake = demoMessages(D);
const auction = demoAuctionMessages(D);

type Any = any;
const mended = (message: unknown, change: (copy: Any) => void) => {
  const copy = structuredClone(message);
  change(copy);
  const result = parseMessage(JSON.stringify(copy));
  if (!result.ok) throw new Error(`refused: ${"problem" in result ? result.problem : ""}`);
  return { message: result.message as Any, repaired: result.repaired };
};

describe("a well-formed message", () => {
  it.each([
    ["live", snake[0]],
    ["availability", snake[1]],
    ["advice", snake[2]],
    ["news", demoNews(snake[2])],
    ["dynasty", demoDynasty(snake[2], "startup")],
    ["auction live", auction[0]],
    ["auction advice", auction[1]],
    ["report", demoDraftReport()],
  ])("%s is read as it is, with nothing left out", (_name, message) => {
    const result = parseMessage(JSON.stringify(message));
    expect(result.ok).toBe(true);
    expect(result).not.toHaveProperty("repaired");
    expect(result.ok && result.message).toEqual(JSON.parse(JSON.stringify(message)));
  });
});

describe("the auction sheet of an advice", () => {
  const adviceBefore = (auction[1] as Any).advice.advice;

  it("drops a bad item and keeps the rest", () => {
    const { message, repaired } = mended(auction[1], (m) => {
      m.advice.auction.options[1] = null;
      m.advice.auction.options[2].price = "free";
      m.advice.auction.nominate[0] = { name: 4 };
    });
    const sheet = message.advice.auction;
    const first = (auction[1] as Any).advice.auction.options;
    expect(sheet.options.map((o: Any) => o.playerId)).toEqual([
      first[0].playerId,
      ...first.slice(3).map((o: Any) => o.playerId),
    ]);
    expect(sheet.nominate.length).toBe((auction[1] as Any).advice.auction.nominate.length - 1);
    expect(repaired).toEqual(["dropped 3 bad item(s) of the auction sheet"]);
    expect(message.auctionItemsDropped).toBe(2);
    expect(message.advice.advice).toEqual(adviceBefore);
  });

  it.each([
    ["options is null", (m: Any) => (m.advice.auction.options = null)],
    ["options is a string", (m: Any) => (m.advice.auction.options = "none")],
    ["options is missing", (m: Any) => delete m.advice.auction.options],
    ["a budget is an object", (m: Any) => (m.advice.auction.budgetLeft = { x: 1 })],
    ["spots left is missing", (m: Any) => delete m.advice.auction.spotsLeft],
    ["the sheet is a string", (m: Any) => (m.advice.auction = "x")],
    ["the sheet is an empty object", (m: Any) => (m.advice.auction = {})],
  ])("drops the whole sheet, not the message or the pick, when %s", (_name, change) => {
    const { message, repaired } = mended(auction[1], change);
    expect(message.advice.auction).toBeUndefined();
    expect(repaired?.some((r) => r.includes("auction sheet"))).toBe(true);
    expect(message.advice.advice).toEqual(adviceBefore);
  });

  it("treats a missing nominate list or onBlock as empty, and drops a bad onBlock", () => {
    const a = mended(auction[1], (m) => delete m.advice.auction.nominate);
    expect(a.message.advice.auction.nominate).toEqual([]);
    const b = mended(auction[1], (m) => (m.advice.auction.onBlock = { name: 4 }));
    expect(b.message.advice.auction.onBlock).toBeNull();
    expect(b.repaired).toEqual(["dropped auction.onBlock"]);
    const c = mended(auction[1], (m) => delete m.advice.auction.onBlock);
    expect(c.message.advice.auction.onBlock).toBeNull();
  });
});

describe("what the panel says when the auction sheet was left out", () => {
  const SENTENCES = /no picks left|No players left to buy|roster is full/i;
  const viewOf = (message: unknown) => {
    let state = EMPTY_STATE;
    for (const m of [auction[0], message])
      state = reduce(state, { kind: "message", message: m as Any });
    const advice = buildView(state, 7, NOW).advice;
    return advice;
  };

  it("says the prices could not be read, not that nothing is left, when the sheet is gone", () => {
    for (const change of [
      (m: Any) => (m.advice.auction.budgetLeft = null),
      (m: Any) => (m.advice.auction.spotsLeft = null),
      (m: Any) => (m.advice.auction.maxBid = "x"),
      (m: Any) => (m.advice.auction.options = null),
      (m: Any) => m.advice.auction.options.forEach((o: Any) => delete o.price),
    ]) {
      const { message } = mended(auction[1], change);
      const advice = viewOf(message);
      expect(advice.status).toBe("none");
      expect(advice.reason).toBe(AUCTION_UNREADABLE);
      expect(advice.reason).not.toMatch(SENTENCES);
    }
  });

  it("says how many players were left off the sheet, and still shows the rest", () => {
    const one = mended(auction[1], (m) => (m.advice.auction.options[0].price = null));
    const advice = viewOf(one.message);
    expect(advice.status).toBe("ready");
    expect(advice.notes).toContain("1 player's price couldn't be read.");
    const two = mended(auction[1], (m) => {
      m.advice.auction.options[0].price = null;
      m.advice.auction.options[1].worth = "x";
    });
    expect(viewOf(two.message).notes).toContain("2 players' prices couldn't be read.");
    const clean = viewOf(auction[1]);
    expect(clean.notes.join(" ")).not.toContain("couldn't be read");
  });

  it("leaves out only the line a bad figure feeds, and keeps the bids", () => {
    const base = viewOf(auction[1]);
    const { message, repaired } = mended(auction[1], (m) => {
      m.advice.auction.othersMaxBid = "lots";
      m.advice.auction.roomHeat = null;
      m.advice.auction.pricesMissing = { x: 1 };
      m.advice.auction.roomMoney = "x";
    });
    const advice = viewOf(message);
    expect(advice.status).toBe("ready");
    expect(advice.auction?.othersMaxBid).toBeNull();
    expect(advice.auction?.heat).toBeNull();
    expect(advice.auction?.rows).toEqual(base.auction?.rows);
    expect(advice.auction?.maxBid).toBe(base.auction?.maxBid);
    expect(advice.notes.join(" ")).not.toContain("no price for");
    expect(repaired).toBeUndefined();
  });
});

describe("other optional parts", () => {
  it("drops a research note whose numbers are not readable", () => {
    const withResearch = structuredClone(snake[2]) as Any;
    withResearch.research = { used: true, reason: null, players: 2, newest: "2027-08-28" };
    expect(parseMessage(JSON.stringify(withResearch))).not.toHaveProperty("repaired");
    for (const change of [
      (m: Any) => delete m.research.players,
      (m: Any) => (m.research.players = { x: 1 }),
      (m: Any) => (m.research.newest = { x: 1 }),
    ]) {
      const { message, repaired } = mended(withResearch, change);
      expect(message.research).toBeNull();
      expect(repaired).toHaveLength(1);
    }
    // A note that says no research was used needs no numbers.
    const none = mended(snake[2], (m) => (m.research = { used: false, reason: "off" }));
    expect(none.repaired).toBeUndefined();
  });

  it("drops a history whose managers are not readable, and keeps a good one", () => {
    const base = structuredClone(snake[1]) as Any;
    base.report.history = {
      draftsUsed: 1,
      managers: [{ managerId: "m1" }],
      managersMatched: 1,
      managersTotal: 1,
      notes: [],
      otherLeagueDrafts: 0,
      seasons: [],
    };
    expect(parseMessage(JSON.stringify(base))).not.toHaveProperty("repaired");
    for (const bad of ["x", [null], [{ managerId: 3 }], undefined]) {
      const { message, repaired } = mended(base, (m) => (m.report.history.managers = bad));
      expect(message.report.history).toBeNull();
      expect(repaired).toHaveLength(1);
      expect(message.report.players).toEqual(base.report.players); // the predictions stay
    }
  });

  it("makes a bad money field null and leaves out a bad slot count", () => {
    const { message, repaired } = mended(auction[0], (m) => {
      m.snapshot.teams[0].budgetLeft = { x: 1 };
      m.snapshot.teams[0].maxBid = "lots";
      const entry = m.snapshot.teams.find((t: Any) => t.entries.length > 0).entries[0];
      entry.auctionAmount = "$5";
      m.snapshot.picks[0].auctionAmount = { x: 1 };
      m.snapshot.context.roster.slots.QB = "one";
    });
    expect(message.snapshot.teams[0].budgetLeft).toBeNull();
    expect(message.snapshot.teams[0].maxBid).toBeNull();
    expect(message.snapshot.picks[0].auctionAmount).toBeNull();
    expect(message.snapshot.context.roster.slots).not.toHaveProperty("QB");
    expect(message.snapshot.context.roster.slots.RB).toBeGreaterThan(0);
    // One note for the slots and one counting the four odd prices; a missing one is no note.
    expect(repaired).toHaveLength(2);
    expect(repaired?.[1]).toBe("4 price(s) or budget(s) on the board were not numbers");
    const missing = mended(auction[0], (m) => {
      for (const team of m.snapshot.teams) delete team.maxBid;
      for (const pick of m.snapshot.picks) delete pick.auctionAmount;
    });
    expect(missing.repaired).toBeUndefined();
    expect(missing.message.snapshot.teams[0].maxBid).toBeNull();
  });
});

describe("what the panel shows after any odd optional part", () => {
  const WATCHED = /auction|budget|maxBid|auctionAmount|roster\.slots|history|research|nominate/;

  function walk(node: unknown, path: (string | number)[], out: [(string | number)[], unknown][]) {
    if (node !== null && typeof node === "object") {
      for (const key of Object.keys(node)) {
        walk((node as Any)[key], [...path, Array.isArray(node) ? Number(key) : key], out);
      }
    }
    if (path.length > 0) out.push([path, node]);
  }

  function shown(base: unknown[], message: unknown): string[] {
    let state = EMPTY_STATE;
    for (const m of base) state = reduce(state, { kind: "message", message: m as Any });
    state = reduce(state, { kind: "message", message: message as Any });
    const bad: string[] = [];
    for (const slot of [7, null]) {
      const view = buildView(state, slot, NOW);
      JSON.stringify(view, (_key, value: unknown) => {
        if (typeof value === "number" && !Number.isFinite(value)) bad.push("non-finite number");
        if (
          typeof value === "string" &&
          /undefined|NaN|\[object|You have no picks left|No players left to buy/.test(value)
        )
          bad.push(value);
        return value;
      });
    }
    return bad;
  }

  const cases: [string, unknown, unknown[]][] = [
    ["advice", snake[2], snake],
    ["auction advice", auction[1], auction],
    ["auction live", auction[0], auction],
    ["availability", snake[1], snake],
  ];
  const research = structuredClone(snake[2]) as Any;
  research.research = { used: true, reason: null, players: 2, newest: "2027-08-28" };
  cases.push(["advice with research", research, snake]);
  const history = structuredClone(snake[1]) as Any;
  history.report.history = {
    draftsUsed: 1,
    managers: [{ managerId: "m1" }],
    managersMatched: 1,
    managersTotal: 1,
    notes: [],
    otherLeagueDrafts: 0,
    seasons: [],
  };
  cases.push(["availability with history", history, snake]);

  it.each(cases)(
    "%s: every odd value in an optional part is read and shown cleanly",
    (_n, message, base) => {
      const paths: [(string | number)[], unknown][] = [];
      walk(message, [], paths);
      const refused: string[] = [];
      const harmed: string[] = [];
      for (const [path, value] of paths) {
        if (!WATCHED.test(path.join("."))) continue;
        const wrongs =
          value === null
            ? [{ x: 1 }]
            : typeof value === "string"
              ? [5, { x: 1 }]
              : typeof value === "number"
                ? ["x", { x: 1 }, null]
                : typeof value === "boolean"
                  ? ["x"]
                  : [null, "x"];
        for (const wrong of [...wrongs, undefined]) {
          const copy = structuredClone(message) as Any;
          let at = copy;
          for (const key of path.slice(0, -1)) at = at[key];
          if (wrong === undefined) {
            if (Array.isArray(at)) continue;
            at[path.at(-1) as string] = undefined;
          } else at[path.at(-1) as string] = wrong;
          const read = parseMessage(JSON.stringify(copy));
          if (!read.ok) {
            refused.push(`${path.join(".")} <- ${JSON.stringify(wrong)}`);
            continue;
          }
          if (shown(base, read.message).length > 0)
            harmed.push(`${path.join(".")} <- ${JSON.stringify(wrong)}`);
        }
      }
      expect(harmed).toEqual([]);
      // Some of these fields are required (a refusal is the right answer for them); none
      // of the auction sheet's parts or the notes are.
      expect(refused.filter((r) => /auction\.|research|history/.test(r))).toEqual([]);
    },
  );
});

describe("the channel", () => {
  it("passes on a mended message, says what was left out, and does not close", () => {
    const timers = new FakeTimers();
    const sockets: FakeSocket[] = [];
    const messages: unknown[] = [];
    const problems: string[] = [];
    const client = new ChannelClient({
      baseUrl: "http://127.0.0.1:8000",
      draftId: "123",
      hello: { token: "t" },
      onStatus: () => undefined,
      onMessage: (m) => messages.push(m),
      onProblem: (p) => problems.push(p),
      createSocket: (url) => {
        const socket = new FakeSocket(url);
        sockets.push(socket);
        return socket;
      },
      timers,
    });
    client.start();
    sockets[0]!.open();
    sockets[0]!.say(snake[0]);
    const bad = structuredClone(auction[1]) as Any;
    bad.advice.auction.options = null;
    sockets[0]!.say(bad);
    expect(messages).toHaveLength(2);
    expect((messages[1] as Any).advice.auction).toBeUndefined();
    expect(problems).toEqual([
      "left out of a message: dropped the auction sheet (a part of it was not readable)",
    ]);
    expect(timers.waiting).toBeGreaterThanOrEqual(0);
  });
});
