/**
 * Whatever the parser lets through, the panel can show. A message that passes
 * `parseMessage` goes straight into the state and the views; a field the views read
 * and the parser doesn't check (a list that is missing, an object that is a number)
 * throws while the panel renders, and the panel then stays blank for the rest of the
 * draft. So: thousands of known-good messages with fields broken at random, and
 * every one that is accepted must reduce and render without throwing.
 */
import { expect, it } from "vitest";

import { parseMessage } from "../src/core/messages";
import { reportView } from "../src/core/report-view";
import { EMPTY_STATE, reduce, type DraftState } from "../src/core/state";
import { buildView } from "../src/core/view";
import {
  demoAuctionBlock,
  demoAuctionMessages,
  demoDraftReport,
  demoDynasty,
  demoMessages,
} from "../src/demo/scenario";
import recorded from "./fixtures/channel-recorded.json";
import { demo, NOW } from "./helpers";

const ODD: readonly unknown[] = [
  null, 0, -1, 1, 1e308, -1e308, 2.5, 1e15, "", "x", "12", true, false, [], {}, [1], { a: 1 },
  "2027-08-28T18:00:00Z", "9999-12-31T23:59:59Z",
]; // prettier-ignore

/** A small seeded generator, so a failure can be run again. */
function generator(seed: number): () => number {
  let state = seed;
  return () => (state = (state * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff;
}

function mutator(random: () => number): (value: unknown) => unknown {
  const pick = <T>(items: readonly T[]): T => items[Math.floor(random() * items.length)] as T;
  const mutate = (value: unknown, depth: number): unknown => {
    if (depth > 7) return value;
    if (Array.isArray(value)) {
      if (value.length === 0) return value;
      const out = [...value];
      const index = Math.floor(random() * out.length);
      const roll = random();
      if (roll < 0.1) out.splice(index, 1);
      else if (roll < 0.2) out.push(out[index]);
      else out[index] = mutate(out[index], depth + 1);
      return out;
    }
    if (value !== null && typeof value === "object") {
      const out: Record<string, unknown> = { ...(value as Record<string, unknown>) };
      const keys = Object.keys(out);
      if (keys.length === 0) return out;
      const key = pick(keys);
      const roll = random();
      if (roll < 0.08) delete out[key];
      else if (roll < 0.35) out[key] = pick(ODD);
      else out[key] = mutate(out[key], depth + 1);
      return out;
    }
    return random() < 0.5 ? pick(ODD) : value;
  };
  return (value) => mutate(mutate(value, 0), 0);
}

function knownGood(): unknown[] {
  const messages: unknown[] = [...(recorded as unknown[])];
  for (const picksMade of [0, 3, 30, 100]) messages.push(...demoMessages(demo({ picksMade })));
  const [auctionLive, auctionAdvice] = demoAuctionMessages(demo({ picksMade: 10 }));
  messages.push(auctionLive, auctionAdvice, demoAuctionBlock(auctionAdvice, NOW));
  messages.push(demoDraftReport());
  const [, , advice] = demoMessages(demo());
  messages.push(demoDynasty(advice, "startup"), demoDynasty(advice, "rookie"));
  return messages;
}

it("shows every message it accepts without throwing", () => {
  const random = generator(20271215);
  const mutate = mutator(random);
  const messages = knownGood();
  const pick = () => messages[Math.floor(random() * messages.length)];
  const thrown: string[] = [];
  let accepted = 0;
  for (let run = 0; run < 3000; run++) {
    let state: DraftState = reduce(EMPTY_STATE, { kind: "status", status: { phase: "open" } });
    const sent = [pick(), pick(), pick()].map((message) =>
      random() < 0.8 ? mutate(message) : message,
    );
    try {
      for (const message of sent) {
        const parsed = parseMessage(JSON.stringify(message));
        // A beat only keeps the connection open: the channel never passes one on.
        if (!parsed.ok || parsed.message.type === "beat") continue;
        accepted++;
        state = reduce(state, { kind: "message", message: parsed.message, heardAt: NOW });
        for (const slot of [null, 1, 7, 64]) {
          buildView(state, slot, NOW + random() * 600_000);
          reportView(state, slot);
        }
      }
    } catch (error) {
      thrown.push(`run ${run}: ${String(error)}`);
    }
  }
  expect(thrown.slice(0, 5)).toEqual([]);
  expect(accepted).toBeGreaterThan(2500); // the broken messages are not all refused (about a third get through; a new field in a message moves the seeded count a little)
});
