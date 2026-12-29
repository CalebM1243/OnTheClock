// @vitest-environment node
/**
 * Every field of a channel message that the client checks today stays checked
 * (found by breaking the checks on purpose: about 270 of them could be deleted with
 * no test noticing). A message with one of these fields of the wrong type must be
 * refused whole, never half-read: a half-read board or advice is a wrong or missing
 * pick on the screen.
 *
 * The list is in fixtures/message-required-fields.json: for each demo message, the
 * paths (array positions as first found) and the kind of wrong value ("null", "object",
 * "number", "string") that parseMessage refused when this was written. Fields the
 * parser does not check are listed in issue #1093, not here.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { parseMessage } from "../src/core/messages";
import {
  demoAuctionMessages,
  demoDraftReport,
  demoDynasty,
  demoMessages,
  demoNews,
} from "../src/demo/scenario";
import { demo } from "./helpers";

const pins = JSON.parse(
  readFileSync(
    fileURLToPath(new URL("fixtures/message-required-fields.json", import.meta.url)),
    "utf8",
  ),
) as Record<string, [(string | number)[], string][]>;

const D = demo({ picksMade: 30 });
const snake = demoMessages(D);
const auction = demoAuctionMessages(D);
const corpus: Record<string, unknown> = {
  live: snake[0],
  availability: snake[1],
  advice: snake[2],
  news: demoNews(snake[2]),
  dynasty: demoDynasty(snake[2], "startup"),
  "auction-live": auction[0],
  "auction-advice": auction[1],
  report: demoDraftReport(),
  block: {
    type: "block",
    at: "2027-08-28T18:00:00Z",
    sentAt: "2027-08-28T18:00:01Z",
    nominatingSlot: 2,
    block: {
      platformId: "9",
      playerKey: "sleeper:9",
      bid: 5,
      bidderSlot: 3,
      nominatorSlot: 2,
      endsAt: "2027-08-28T18:00:30Z",
    },
  },
  moved: { type: "moved", draftId: `espn-${"a".repeat(32)}`, slot: 3 },
};
const WRONG: Record<string, unknown> = { null: null, object: { bad: 1 }, number: 5, string: "x" };

describe("the demo messages are read", () => {
  it.each(Object.keys(corpus))("%s is accepted as it is", (name) => {
    expect(parseMessage(JSON.stringify(corpus[name])).ok).toBe(true);
  });
});

describe("a checked field of the wrong kind refuses the whole message", () => {
  for (const [name, list] of Object.entries(pins)) {
    it(`${name}: ${String(list.length)} fields`, () => {
      const missed: string[] = [];
      for (const [path, kind] of list) {
        const copy = structuredClone(corpus[name]) as Record<string, unknown>;
        let at: Record<string, unknown> = copy;
        for (const key of path.slice(0, -1)) at = at[key] as Record<string, unknown>;
        at[String(path.at(-1))] = WRONG[kind];
        if (parseMessage(JSON.stringify(copy)).ok) missed.push(`${path.join(".")} <- ${kind}`);
      }
      expect(missed).toEqual([]);
    });
  }
});
