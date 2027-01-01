import { describe, expect, it } from "vitest";

import { SLEEPER_BLOCK, readBlockMessage } from "../src/core/auction-block";
import {
  SLEEPER_DRAFT_CHANGED,
  draftChanged,
  readDraftChanged,
  MAX_HINT_SCAN_CHARS,
  SLEEPER_PICK_SEEN,
  mentionsPick,
  readPickSeen,
} from "../src/core/sleeper";
import { HINT_GAP_MS, installSleeperTap } from "../src/extension/sleeper-tap";
import recorded from "./fixtures/sleeper-auction-frames.json";

const DRAFT = "1180000000000000101";
const PAGE = `https://sleeper.com/draft/nfl/${DRAFT}`;

describe("mentionsPick", () => {
  it("takes a message that names the draft and a pick", () => {
    const frame = JSON.stringify([
      null,
      null,
      `draft:${DRAFT}`,
      "player_picked",
      { pick_no: 4, player_id: "4034", draft_id: DRAFT },
    ]);
    expect(mentionsPick(frame, DRAFT)).toBe(true);
    // Copied into this file's own ArrayBuffer: in the test pool the encoder's belongs to Node.
    expect(mentionsPick(new Uint8Array(new TextEncoder().encode(frame)).buffer, DRAFT)).toBe(true);
  });

  it("leaves out other drafts, other news, and what it can't or won't read", () => {
    expect(mentionsPick(`{"draft_id":"999","pick_no":1}`, DRAFT)).toBe(false);
    expect(mentionsPick(`{"topic":"draft:${DRAFT}","event":"chat"}`, DRAFT)).toBe(false);
    expect(mentionsPick(`{"pick_no":1}`, "")).toBe(false);
    expect(mentionsPick(`pick ${DRAFT}`.padEnd(MAX_HINT_SCAN_CHARS + 1, " "), DRAFT)).toBe(false);
    expect(mentionsPick(new ArrayBuffer(MAX_HINT_SCAN_CHARS + 1), DRAFT)).toBe(false);
    expect(mentionsPick(null, DRAFT)).toBe(false);
    expect(mentionsPick({ pick: DRAFT }, DRAFT)).toBe(false);
  });
});

describe("readPickSeen", () => {
  it("reads the tap's hint and nothing else", () => {
    expect(readPickSeen({ kind: SLEEPER_PICK_SEEN, draftId: DRAFT })).toBe(DRAFT);
    expect(readPickSeen({ kind: SLEEPER_PICK_SEEN, draftId: "drop table" })).toBeNull();
    expect(readPickSeen({ kind: SLEEPER_PICK_SEEN, draftId: 5 })).toBeNull();
    expect(readPickSeen({ kind: "other", draftId: DRAFT })).toBeNull();
    expect(readPickSeen("hello")).toBeNull();
    expect(readPickSeen(null)).toBeNull();
  });
});

class FakePageSocket {
  readonly listeners: ((event: { data: unknown }) => void)[] = [];
  constructor(readonly url: string) {}
  addEventListener(_type: "message", listener: (event: { data: unknown }) => void): void {
    this.listeners.push(listener);
  }
  hear(data: unknown): void {
    for (const listener of this.listeners) listener({ data });
  }
}

class Page {
  readonly location = { href: PAGE, origin: "https://sleeper.com" };
  readonly posted: { message: unknown; origin: string }[] = [];
  WebSocket = FakePageSocket as unknown as typeof WebSocket;
  __ontheclockSleeperTap?: boolean;
  now = 0;

  postMessage(message: unknown, origin: string): void {
    this.posted.push({ message, origin });
  }
  open(url = "wss://sleeper.com/socket/websocket"): FakePageSocket {
    return new this.WebSocket(url) as unknown as FakePageSocket;
  }
}

const PICK = `{"topic":"draft:${DRAFT}","event":"player_picked","payload":{"pick_no":3}}`;
const hint = {
  message: { kind: SLEEPER_PICK_SEEN, draftId: DRAFT },
  origin: "https://sleeper.com",
};

describe("installSleeperTap", () => {
  it("posts a bare hint for a pick in the draft the page shows", () => {
    const page = new Page();
    expect(installSleeperTap(page, () => page.now)).toBe(true);
    const socket = page.open();
    expect(socket).toBeInstanceOf(FakePageSocket);
    socket.hear(`{"topic":"draft:${DRAFT}","event":"chat"}`);
    socket.hear(`{"topic":"draft:42","event":"player_picked"}`);
    expect(page.posted).toEqual([]);
    socket.hear(PICK);
    expect(page.posted).toEqual([hint]);
  });

  it("makes one hint of a pick told in several messages, and one more after the gap", () => {
    const page = new Page();
    const waiting: { run: () => void; ms: number }[] = [];
    installSleeperTap(
      page,
      () => page.now,
      (run, ms) => waiting.push({ run, ms }),
    );
    const socket = page.open();
    socket.hear(PICK);
    page.now += 100;
    socket.hear(PICK); // may be the next pick: held, not dropped
    socket.hear(PICK);
    expect(page.posted).toHaveLength(1);
    expect(waiting.map((one) => one.ms)).toEqual([HINT_GAP_MS - 100]);
    page.now += HINT_GAP_MS - 100;
    waiting[0]!.run();
    expect(page.posted).toEqual([hint, hint]);
    // Past the gap a pick is told at once again.
    page.now += HINT_GAP_MS;
    socket.hear(PICK);
    expect(page.posted).toHaveLength(3);
    expect(waiting).toHaveLength(1);
  });

  it("follows the page from one address to the next, as Sleeper's app moves", () => {
    const page = new Page();
    page.location.href = "https://sleeper.com/leagues/1";
    installSleeperTap(page, () => page.now);
    const socket = page.open();
    socket.hear(PICK);
    expect(page.posted).toEqual([]);
    page.location.href = PAGE;
    socket.hear(PICK);
    expect(page.posted).toEqual([hint]);
  });

  it("installs once", () => {
    const page = new Page();
    installSleeperTap(page);
    const wrapped = page.WebSocket;
    expect(installSleeperTap(page)).toBe(false);
    expect(page.WebSocket).toBe(wrapped);
  });

  it("never breaks the page's socket", () => {
    const page = new Page();
    installSleeperTap(page, () => page.now);
    const socket = page.open();
    page.postMessage = () => {
      throw new Error("detached");
    };
    expect(() => socket.hear(PICK)).not.toThrow();
    const broken = new Page();
    broken.WebSocket = class {
      constructor(readonly url: string) {}
      addEventListener(): void {
        throw new Error("no listeners here");
      }
    } as unknown as typeof WebSocket;
    installSleeperTap(broken);
    expect(() => broken.open()).not.toThrow();
  });
});

describe("installSleeperTap in an auction", () => {
  const recording = recorded as { draftId: string; frames: { note: string; frame: unknown[] }[] };
  const text = (note: string): string =>
    JSON.stringify(recording.frames.find((entry) => entry.note === note)!.frame);

  it("passes on the block from the recorded frames, and nothing of the rest", () => {
    const page = new Page();
    page.location.href = `https://sleeper.com/draft/nfl/${recording.draftId}`;
    installSleeperTap(page, () => page.now);
    const socket = page.open();
    socket.hear(text("heartbeat reply"));
    socket.hear(text("team 1 bids $3 on 4034"));
    expect(page.posted.filter((post) => readBlockMessage(post.message) !== null)).toEqual([]);
    socket.hear(text("team 1 now holds 4034 at $3"));
    const blocks = page.posted.filter((post) => readBlockMessage(post.message) !== null);
    expect(blocks).toEqual([
      {
        origin: "https://sleeper.com",
        message: {
          kind: SLEEPER_BLOCK,
          draftId: recording.draftId,
          news: {
            block: {
              playerId: "4034",
              bid: 3,
              bidderSlot: 1,
              nominatorSlot: 2,
              endsAt: Date.parse("2026-12-13T00:12:48.330Z"),
            },
            at: 1797120697507,
          },
        },
      },
    ]);
    // No user ids or names cross the page: only the block's own fields.
    expect(JSON.stringify(blocks)).not.toContain("100000000000000001");
  });

  it("tells nothing about a draft the page doesn't show", () => {
    const page = new Page();
    installSleeperTap(page, () => page.now);
    page.open().hear(text("team 1 now holds 4034 at $3"));
    expect(page.posted.filter((post) => readBlockMessage(post.message) !== null)).toEqual([]);
  });
});

describe("news that the draft itself changed (#1213)", () => {
  const frame = (event: string, topic = `draft:${DRAFT}`) =>
    JSON.stringify([null, null, topic, event, { draft_id: DRAFT, status: "paused" }]);

  it("is a draft_updated frame of this draft, other than for a pick", () => {
    expect(draftChanged(frame("draft_updated"), DRAFT)).toBe(true);
    expect(draftChanged(frame("draft_updated_by_pause"), DRAFT)).toBe(true);
    expect(draftChanged(frame("draft_updated_by_pick"), DRAFT)).toBe(false);
    expect(draftChanged(frame("draft_updated", "draft:42"), DRAFT)).toBe(false);
    expect(draftChanged(frame("player_picked"), DRAFT)).toBe(false);
    expect(draftChanged(`{"draft_updated": "${DRAFT}"}`, DRAFT)).toBe(false);
    expect(draftChanged('["draft_updated', DRAFT)).toBe(false);
    expect(draftChanged(null, DRAFT)).toBe(false);
  });

  it("is read from the tap's message and nothing else", () => {
    expect(readDraftChanged({ kind: SLEEPER_DRAFT_CHANGED, draftId: DRAFT })).toBe(DRAFT);
    expect(readDraftChanged({ kind: SLEEPER_DRAFT_CHANGED, draftId: "x" })).toBeNull();
    expect(readDraftChanged({ kind: SLEEPER_PICK_SEEN, draftId: DRAFT })).toBeNull();
  });

  it("carries who chooses from the page's script to the panel (#1273)", () => {
    const page = new Page();
    installSleeperTap(page, () => page.now);
    const moment = { last_action_at: "5000", nominating_slot: "4" };
    const body = { draft_id: DRAFT, type: "auction", status: "drafting", metadata: moment };
    page.open().hear(JSON.stringify([null, null, `draft:${DRAFT}`, "draft_updated", body]));
    const heard = page.posted.map((p) => readBlockMessage(p.message)).find((m) => m !== null);
    expect(heard?.news.nominatingSlot).toBe(4);
  });

  it("is not told as a pick as well, though the draft speaks of its pick timer", () => {
    const page = new Page();
    installSleeperTap(page, () => page.now);
    const body = { draft_id: DRAFT, status: "paused", settings: { pick_timer: 90 } };
    page.open().hear(JSON.stringify([null, null, `draft:${DRAFT}`, "draft_updated", body]));
    expect(page.posted.filter((p) => readPickSeen(p.message) !== null)).toEqual([]);
    // (A pick's own copy of the draft still is.)
    const picked = JSON.stringify([null, null, `draft:${DRAFT}`, "draft_updated_by_pick", body]);
    page.open().hear(picked);
    expect(page.posted.filter((p) => readPickSeen(p.message) !== null)).toHaveLength(1);
  });

  it("is passed on by the tap", () => {
    const page = new Page();
    installSleeperTap(page, () => page.now);
    page.open().hear(frame("draft_updated"));
    expect(page.posted.map((p) => p.message)).toContainEqual({
      kind: SLEEPER_DRAFT_CHANGED,
      draftId: DRAFT,
    });
  });
});
