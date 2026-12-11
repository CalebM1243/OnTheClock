import { describe, expect, it } from "vitest";

import {
  MAX_HINT_SCAN_CHARS,
  SLEEPER_PICK_SEEN,
  mentionsPick,
  readPickSeen,
} from "../src/core/sleeper";
import { HINT_GAP_MS, installSleeperTap } from "../src/extension/sleeper-tap";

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
    expect(mentionsPick(new TextEncoder().encode(frame).buffer, DRAFT)).toBe(true);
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

  it("makes one hint of a pick told in several messages", () => {
    const page = new Page();
    installSleeperTap(page, () => page.now);
    const socket = page.open();
    socket.hear(PICK);
    page.now += HINT_GAP_MS - 1;
    socket.hear(PICK);
    expect(page.posted).toHaveLength(1);
    page.now += 1;
    socket.hear(PICK);
    expect(page.posted).toHaveLength(2);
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
