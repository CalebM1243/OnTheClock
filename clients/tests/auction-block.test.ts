// @vitest-environment node
import { describe, expect, it } from "vitest";

import {
  MAX_DRAFT_CHARS,
  SLEEPER_API,
  SLEEPER_BLOCK,
  blockFromDraft,
  blockFromFrame,
  blockFromServer,
  readBlockMessage,
  readSleeperDraft,
  type Fetcher,
} from "../src/core/auction-block";
import { EMPTY_STATE, reduce } from "../src/core/state";
import { MAX_HINT_SCAN_CHARS } from "../src/core/sleeper";
import recorded from "./fixtures/sleeper-auction-frames.json";

/** Frames recorded from Sleeper's draft page in a live auction mock (ids replaced). */
interface Recording {
  readonly draftId: string;
  readonly frames: readonly { readonly note: string; readonly frame: unknown[] }[];
  readonly apiDraft: { readonly draft: Record<string, unknown> };
}

const RECORDING = recorded as unknown as Recording;
const DRAFT = RECORDING.draftId;
/** Each frame as the socket sent it: compact JSON text. */
const FRAMES = RECORDING.frames.map((entry) => ({
  note: entry.note,
  text: JSON.stringify(entry.frame),
}));

function frame(note: string): string {
  const found = FRAMES.find((entry) => entry.note === note);
  if (found === undefined) throw new Error(`no recorded frame "${note}"`);
  return found.text;
}

/** A recorded draft frame with its draft object changed by `change`. */
function changed(note: string, change: (draft: Record<string, any>) => void): string {
  const parsed = JSON.parse(frame(note)) as [unknown, unknown, string, string, Record<string, any>];
  change(parsed[4]);
  return JSON.stringify(parsed);
}

const GIBBS_UP = "team 1 puts up 9221 at $1";
const CMC_UP = "team 2 (CPU) puts up 4034 at $1";
const CMC_RAISED = "team 1 now holds 4034 at $3";

describe("blockFromFrame, on a recorded Sleeper auction", () => {
  it("follows the block through nominations, a bid and a sale", () => {
    const told = FRAMES.map(({ note, text }) => [note, blockFromFrame(text, DRAFT)]);
    expect(told).toEqual([
      ["heartbeat reply", null],
      ["draft started: no one up yet", { block: null, at: 0 }],
      ["team 1 (the person) to nominate", { block: null, at: 1797120571168, nominatingSlot: 1 }],
      [
        "team 1 hovers a player before nominating: still no one up",
        { block: null, at: 1797120583719, nominatingSlot: 1 },
      ],
      [
        GIBBS_UP,
        {
          block: {
            playerId: "9221",
            bid: 1,
            bidderSlot: 1,
            nominatorSlot: 1,
            endsAt: Date.parse("2026-12-13T00:11:17.835Z"),
          },
          at: 1797120587835,
        },
      ],
      ["9221 sold to team 1 for $1", null],
      [
        "after the sale: team 2 to nominate, no one up",
        { block: null, at: 1797120677282, nominatingSlot: 2 },
      ],
      [
        CMC_UP,
        {
          block: {
            playerId: "4034",
            bid: 1,
            bidderSlot: 2,
            nominatorSlot: 2,
            endsAt: Date.parse("2026-12-13T00:12:48.330Z"),
          },
          at: 1797120678330,
        },
      ],
      ["team 1 bids $3 on 4034", null],
      [
        CMC_RAISED,
        {
          block: {
            playerId: "4034",
            bid: 3,
            bidderSlot: 1,
            nominatorSlot: 2,
            endsAt: Date.parse("2026-12-13T00:12:48.330Z"),
          },
          at: 1797120697507,
        },
      ],
      [
        "4034 sold; team 3 (CPU) puts up 9509 at $1",
        {
          block: expect.objectContaining({ playerId: "9509", bid: 1, bidderSlot: 3 }),
          at: 1797120769415,
        },
      ],
    ]);
  });

  it("reads a frame that came as bytes the same way", () => {
    const bytes = new TextEncoder().encode(frame(CMC_RAISED)).buffer;
    expect(blockFromFrame(bytes, DRAFT)).toEqual(blockFromFrame(frame(CMC_RAISED), DRAFT));
  });

  it("says nothing about another draft, a snake draft, or what isn't a draft frame", () => {
    expect(blockFromFrame(frame(CMC_RAISED), "42")).toBeNull();
    expect(blockFromFrame(frame(CMC_RAISED).replaceAll(DRAFT, "42"), DRAFT)).toBeNull();
    const snake = changed(CMC_RAISED, (draft) => (draft.type = "snake"));
    expect(blockFromFrame(snake, DRAFT)).toBeNull();
    const topic = JSON.parse(frame(CMC_RAISED));
    topic[2] = "user:1";
    expect(blockFromFrame(JSON.stringify(topic), DRAFT)).toBeNull();
    const event = JSON.parse(frame(CMC_RAISED));
    event[3] = "chat_updated";
    expect(blockFromFrame(JSON.stringify(event), DRAFT)).toBeNull();
    expect(blockFromFrame(`{"event":"draft_updated","draft_id":"${DRAFT}"}`, DRAFT)).toBeNull();
    expect(blockFromFrame(`[null,"draft_updated"`, DRAFT)).toBeNull();
    expect(blockFromFrame({ event: "draft_updated" }, DRAFT)).toBeNull();
    const huge = frame(CMC_RAISED).replace(
      '"description":""',
      `"description":"${"x".repeat(MAX_HINT_SCAN_CHARS)}"`,
    );
    expect(blockFromFrame(huge, DRAFT)).toBeNull();
  });
});

describe("blockFromServer", () => {
  const now = (block: unknown, nominatingSlot: number | null) =>
    ({
      block,
      nominatingSlot,
      at: "2026-12-13T00:11:18Z",
      sentAt: "2026-12-13T00:11:19Z",
    }) as never;
  const up = {
    platformId: "4034",
    playerKey: "sleeper:4034",
    bid: 1,
    bidderSlot: 2,
    nominatorSlot: 2,
    endsAt: "2026-12-13T00:12:48Z",
  };

  it("carries the choosing team only with nobody up", () => {
    expect(blockFromServer(now(null, 4))).toEqual({
      block: null,
      at: Date.parse("2026-12-13T00:11:18Z"),
      nominatingSlot: 4,
    });
    expect("nominatingSlot" in blockFromServer(now(null, null))).toBe(false);
    // Somebody is up: the block says who put him up, whatever else the server said.
    const told = blockFromServer(now(up, 3));
    expect(told.block?.playerId).toBe("4034");
    expect("nominatingSlot" in told).toBe(false);
  });
});

describe("blockFromDraft", () => {
  it("reads the public API's draft the way it reads the socket's", () => {
    expect(blockFromDraft(RECORDING.apiDraft.draft, DRAFT)).toEqual(
      blockFromFrame(frame(GIBBS_UP), DRAFT),
    );
  });

  /** The block once one metadata field of the CMC frame is changed. */
  function withMeta(field: string, value: unknown) {
    const text = changed(CMC_RAISED, (draft) => (draft.metadata[field] = value));
    return blockFromFrame(text, DRAFT);
  }

  it("leaves out what doesn't check, rather than show a wrong number", () => {
    expect(withMeta("highest_offer", "a lot")!.block).toBeNull();
    expect(withMeta("highest_offer", "-3")!.block).toBeNull();
    expect(withMeta("highest_offer", 7)!.block).toMatchObject({ bid: 7 });
    expect(withMeta("nominated_player_id", "<b>4034</b>")!.block).toBeNull();
    expect(withMeta("nominated_player_id", 4034)!.block).toBeNull();
    expect(withMeta("nominated_player_id", "DET")!.block).toMatchObject({ playerId: "DET" });
    expect(withMeta("offering_slot", "99")!.block).toMatchObject({ bidderSlot: null });
    expect(withMeta("offering_slot", "0")!.block).toMatchObject({ bidderSlot: null });
    expect(withMeta("nominating_slot", "")!.block).toMatchObject({ nominatorSlot: null });
    expect(withMeta("timer_end_at", "soon")!.block).toMatchObject({ endsAt: null });
    expect(withMeta("last_action_at", "yesterday")).toMatchObject({ at: 0 });
  });

  it("shows nobody up while the draft is paused or over, or when it lacks metadata", () => {
    for (const status of ["paused", "complete", "pre_draft"]) {
      const text = changed(CMC_RAISED, (draft) => (draft.status = status));
      expect(blockFromFrame(text, DRAFT)).toEqual({ block: null, at: 1797120697507 });
    }
    expect(blockFromDraft({ ...RECORDING.apiDraft.draft, metadata: null }, DRAFT)).toBeNull();
    expect(blockFromDraft(null, DRAFT)).toBeNull();
    expect(blockFromDraft([RECORDING.apiDraft.draft], DRAFT)).toBeNull();
  });
});

describe("readBlockMessage", () => {
  const news = blockFromFrame(frame(CMC_RAISED), DRAFT)!;

  it("reads what the tap posts, after it crosses the page", () => {
    const posted = structuredClone({ kind: SLEEPER_BLOCK, draftId: DRAFT, news });
    expect(readBlockMessage(posted)).toEqual({ draftId: DRAFT, news });
    const nobody = { kind: SLEEPER_BLOCK, draftId: DRAFT, news: { block: null, at: 5 } };
    expect(readBlockMessage(nobody)).toEqual({ draftId: DRAFT, news: { block: null, at: 5 } });
  });

  it.each([
    ["another kind", { kind: "ontheclock-sleeper-pick-seen" }],
    ["a bad draft id", { draftId: "drop table" }],
    ["no news", { news: null }],
    ["a time in words", { news: { ...news, at: "now" } }],
    ["a negative time", { news: { ...news, at: -1 } }],
    ["a bid in words", { news: { ...news, block: { ...news.block, bid: "3" } } }],
    ["a fractional bid", { news: { ...news, block: { ...news.block, bid: 2.5 } } }],
    ["slot 0", { news: { ...news, block: { ...news.block, bidderSlot: 0 } } }],
    ["a slot in words", { news: { ...news, block: { ...news.block, nominatorSlot: "2" } } }],
    ["markup for a player", { news: { ...news, block: { ...news.block, playerId: "<i>" } } }],
    ["an endless end", { news: { ...news, block: { ...news.block, endsAt: Infinity } } }],
    ["a block that is a list", { news: { ...news, block: [] } }],
  ])("refuses %s", (_name, change) => {
    expect(readBlockMessage({ kind: SLEEPER_BLOCK, draftId: DRAFT, news, ...change })).toBeNull();
  });

  it("refuses what isn't a message at all", () => {
    expect(readBlockMessage(null)).toBeNull();
    expect(readBlockMessage("block")).toBeNull();
  });
});

describe("readSleeperDraft", () => {
  function answering(body: string, status = 200) {
    const calls: { url: string; init: RequestInit }[] = [];
    const fetcher: Fetcher = (url, init) => {
      calls.push({ url, init });
      return Promise.resolve(new Response(body, { status }));
    };
    return { calls, fetcher };
  }

  it("asks Sleeper's API for the draft, past its cache and without cookies", async () => {
    const { calls, fetcher } = answering(JSON.stringify(RECORDING.apiDraft.draft));
    const draft = await readSleeperDraft(fetcher, DRAFT, 1234);
    expect(blockFromDraft(draft, DRAFT)).toEqual(blockFromFrame(frame(GIBBS_UP), DRAFT));
    expect(calls).toHaveLength(1);
    expect(calls[0]!.url).toBe(`${SLEEPER_API}/draft/${DRAFT}?_=1234`);
    expect(calls[0]!.init).toMatchObject({ credentials: "omit", cache: "no-store" });
    expect(calls[0]!.init.signal).toBeInstanceOf(AbortSignal);
  });

  it("gives null for an error, a non-draft answer, too much, or a bad id", async () => {
    expect(await readSleeperDraft(answering("{}", 404).fetcher, DRAFT)).toBeNull();
    expect(await readSleeperDraft(answering("<html>").fetcher, DRAFT)).toBeNull();
    const big = answering(`"${"x".repeat(MAX_DRAFT_CHARS)}"`);
    expect(await readSleeperDraft(big.fetcher, DRAFT)).toBeNull();
    const bad = answering("{}");
    expect(await readSleeperDraft(bad.fetcher, "../user/1")).toBeNull();
    expect(bad.calls).toEqual([]);
  });
});

describe("who chooses, across the page (#1273)", () => {
  const draft = {
    draft_id: DRAFT,
    type: "auction",
    status: "drafting",
    metadata: { last_action_at: "5000", nominating_slot: "4" },
  };
  const post = (news: unknown) =>
    readBlockMessage(structuredClone({ kind: SLEEPER_BLOCK, draftId: DRAFT, news }));

  it("is read as the page's script sent it", () => {
    const news = blockFromDraft(draft, DRAFT);
    expect(news).toEqual({ block: null, at: 5000, nominatingSlot: 4 });
    expect(post(news)?.news).toEqual(news);
  });

  it("refuses a slot that is none", () => {
    for (const nominatingSlot of [0, "4", 2.5, 65])
      expect(post({ block: null, at: 5, nominatingSlot })).toBeNull();
    expect(post({ block: null, at: 5, nominatingSlot: null })?.news).toEqual({
      block: null,
      at: 5,
    });
  });

  it("survives the page saying the same moment after the server", () => {
    const own = post(blockFromDraft(draft, DRAFT))!.news;
    const told = reduce(EMPTY_STATE, {
      kind: "block",
      news: { block: null, at: 5000, nominatingSlot: 4 },
    });
    expect(reduce(told, { kind: "block", news: own }).block?.nominatingSlot).toBe(4);
  });
});
