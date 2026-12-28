import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DraftSnapshot } from "../src/core/api.gen";
import type { DraftState, DraftStore } from "../src/core/state";
import { BigScreen, CARD_MS, cellSize, IDLE_MS } from "../src/dashboard/BigScreen";
import { lost, nextPicker, strip } from "../src/dashboard/big-screen-words";
import { LiveDraft } from "../src/dashboard/live-part";
import { liveBoard } from "../src/dashboard/live-board";
import { NOW, auctionState, demoState } from "./helpers";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  delete (HTMLElement.prototype as { requestFullscreen?: unknown }).requestFullscreen;
});

function fakeStore(first: DraftState) {
  const listeners = new Set<(state: DraftState) => void>();
  const store = {
    state: first,
    subscribe(listener: (state: DraftState) => void) {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
    set(next: DraftState) {
      store.state = next;
      void act(() => {
        for (const listener of listeners) listener(next);
      });
    },
  };
  return store as unknown as typeof store & DraftStore;
}

/** The state with its board changed. */
function withBoard(state: DraftState, change: Partial<DraftSnapshot>): DraftState {
  const live = state.live!;
  return { ...state, live: { ...live, snapshot: { ...live.snapshot, ...change } } };
}

const board = (state: DraftState) => state.live!.snapshot;
/** The demo draft cut back to its first `n` picks. */
const upTo = (state: DraftState, n: number) =>
  withBoard(state, { picks: board(state).picks.slice(0, n) });

const open = (state: DraftState) => {
  const store = fakeStore(state);
  const onClose = vi.fn();
  const view = render(<BigScreen store={store} onClose={onClose} now={() => NOW} />);
  return { store, onClose, view };
};
const card = () => document.querySelector(".otd-big-card")?.textContent ?? null;

describe("the cell size", () => {
  const widths = [1280, 1920, 3840];
  it.each([8, 12, 16])("fits %i teams across a TV without scrolling sideways", (teams) => {
    for (const width of widths) {
      // The table's least width, inside the screen's sides and the scrollbar.
      expect(36 + teams * (cellSize(width, teams) + 4)).toBeLessThanOrEqual(width - 56);
    }
  });

  it("stops shrinking for 32 teams, which scroll", () => {
    expect(cellSize(1280, 32)).toBe(64);
    expect(cellSize(3840, 32)).toBeGreaterThan(64);
  });
});

describe("the top of the screen", () => {
  it("names who is on the clock, the time, the pick and who is next", () => {
    const state = demoState({ picksMade: 30 });
    const words = strip(state, board(state), NOW);
    expect(words.label).toBe("On the clock");
    expect(words.time).toMatch(/^\d+:\d\d$/);
    expect(words.side[0]).toBe("Round 3, pick 7");
    expect(words.side[1]).toMatch(/^Next: /);
  });

  it("gives a traded pick to its new owner, and no next pick after the last", () => {
    const state = demoState({ picksMade: 30 });
    const snapshot = board(state);
    const { slotToManagerId, managers } = snapshot.context;
    const before = nextPicker(snapshot);
    // Pick 32 is column 8 of the third round; hand it to the team in column 1.
    const context = {
      ...snapshot.context,
      tradedPicks: [
        {
          round: 3,
          originalManagerId: slotToManagerId["8"]!,
          ownerManagerId: slotToManagerId["1"]!,
        },
      ],
    };
    const after = nextPicker({ ...snapshot, context });
    expect(after).not.toBe(before);
    const owner = managers.find((m) => m.platformId === slotToManagerId["1"]);
    expect(after).toBe(owner?.teamName ?? owner?.displayName);
    const total = context.settings.teams * context.settings.rounds;
    const last = { ...snapshot.onTheClock!, pickNo: total };
    expect(nextPicker({ ...snapshot, onTheClock: last })).toBeNull();
  });

  it("says a pause, the end and a draft that hasn't begun", () => {
    const state = demoState();
    const said = (status: DraftSnapshot["status"]) =>
      strip(state, { ...board(state), status }, NOW).name;
    expect(said("paused")).toBe("Draft paused");
    expect(said("complete")).toBe("The draft is over");
    expect(said("pre_draft")).toBe("The draft hasn't started");
  });

  it("knows when the draft is lost, but not once it is over", () => {
    const state = demoState();
    expect(lost(state)).toBe(false);
    const gone: DraftState = { ...state, connection: { phase: "connecting", attempt: 2 } };
    expect(lost(gone)).toBe(true);
    expect(lost(withBoard(state, { stale: true }))).toBe(true);
    expect(lost(withBoard(gone, { status: "complete" }))).toBe(false);
  });

  it("in an auction says who is up, the bid and who has it", () => {
    const base = auctionState();
    const sheet = base.advice!.advice.auction!;
    const option = sheet.options[0] ?? sheet.onBlock ?? sheet.nominate[0];
    const block = {
      playerId: option?.playerId ?? "none",
      bid: 31,
      bidderSlot: 3,
      nominatorSlot: 1,
      endsAt: NOW + 9_000,
    };
    const up = strip({ ...base, block: { block, at: NOW } }, board(base), NOW);
    expect(up.label).toBe("Up for bids");
    expect(up.side[0]).toBe("High bid $31");
    expect(up.side).toHaveLength(2);
    expect(up.side.join(" ")).not.toMatch(/you/i);
    expect(up.time).toBe("0:09");
    const between = { ...base, block: { block: null, at: NOW, nominatingSlot: 3 } };
    expect(strip(between, board(base), NOW).label).toBe("Choosing a player");
  });
});

describe("a new pick", () => {
  it("is held up for four seconds, then left to the board", () => {
    vi.useFakeTimers();
    const full = demoState({ picksMade: 40 });
    const { store } = open(upTo(full, 20));
    expect(card()).toBeNull();
    store.set(upTo(full, 21));
    expect(card()).toContain(board(full).picks[20]!.player.name);
    expect(card()).toMatch(/Round 2, pick \d+/);
    void act(() => {
      vi.advanceTimersByTime(CARD_MS);
    });
    expect(card()).toBeNull();
  });

  it("is the newest of five at once, and goes when it is undone", () => {
    const full = demoState({ picksMade: 40 });
    const { store } = open(upTo(full, 20));
    store.set(upTo(full, 25));
    expect(document.querySelectorAll(".otd-big-card")).toHaveLength(1);
    expect(card()).toContain(board(full).picks[24]!.player.name);
    store.set(upTo(full, 24));
    expect(card()).toBeNull();
  });

  it("gives the price of an auction sale", () => {
    const base = auctionState();
    const picks = board(base).picks.map((pick) => ({ ...pick, auctionAmount: 45 }));
    const { store } = open(withBoard(base, { picks: picks.slice(0, 5) }));
    store.set(withBoard(base, { picks: picks.slice(0, 6) }));
    expect(card()).toContain("$45");
  });
});

describe("full screen and leaving", () => {
  it("fills the window when full screen is refused", async () => {
    const ask = vi.fn(() => Promise.reject(new Error("no")));
    (HTMLElement.prototype as { requestFullscreen?: unknown }).requestFullscreen = ask;
    const { onClose } = open(demoState());
    await act(() => Promise.resolve());
    expect(ask).toHaveBeenCalled();
    expect(screen.getByRole("region", { name: "Draft board" })).toBeTruthy();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("closes on Close, on Escape and when full screen is left", () => {
    const { onClose } = open(demoState());
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    fireEvent(document.querySelector("dialog")!, new Event("cancel", { cancelable: true }));
    expect(onClose).toHaveBeenCalledTimes(2);
    let element: Element | null = document.body;
    Object.defineProperty(document, "fullscreenElement", {
      configurable: true,
      get: () => element,
    });
    const exit = vi.fn(() => Promise.resolve());
    document.exitFullscreen = exit;
    fireEvent(document, new Event("fullscreenchange"));
    element = null;
    fireEvent(document, new Event("fullscreenchange"));
    expect(onClose).toHaveBeenCalledTimes(3);
    Reflect.deleteProperty(document, "fullscreenElement");
  });

  it("fades the pointer and Close after three still seconds", () => {
    vi.useFakeTimers();
    open(demoState());
    const dialog = document.querySelector("dialog")!;
    void act(() => {
      vi.advanceTimersByTime(IDLE_MS);
    });
    expect(dialog.hasAttribute("data-idle")).toBe(true);
    fireEvent.pointerMove(window);
    expect(dialog.hasAttribute("data-idle")).toBe(false);
  });

  it("keeps the board and says it is waiting when the connection goes", () => {
    const { store } = open(demoState());
    store.set({ ...store.state, connection: { phase: "connecting", attempt: 2 } });
    expect(screen.getByText("Waiting for the draft site…")).toBeTruthy();
    expect(screen.getByRole("region", { name: "Draft board" })).toBeTruthy();
  });
});

describe("on the live draft page", () => {
  it("has its button only where the page gave it one", () => {
    const snapshot = board(demoState());
    render(liveBoard(snapshot, 7).body("grid", () => undefined));
    expect(screen.queryByText("Big screen")).toBeNull();
  });

  it("draws nothing of the person's, and gives focus back on closing", async () => {
    // Pick 30 made, column 7 on the clock next but one: a turn is coming.
    const state = demoState({ picksMade: 29, slot: 7 });
    const advised = state.advice!.advice.advice.options.map((o) => o.name);
    const made = new Set(board(state).picks.map((p) => p.player.name));
    const star = state.advice!.advice.advice.options[0]!;
    render(
      <LiveDraft
        app={{ serverUrl: "https://example.test", fetch: () => Promise.reject(new Error()) }}
        token="t"
        draftId="d"
        store={fakeStore(state)}
        slot={7}
        now={() => NOW}
        initialTab="board"
        tags={new Map([[star.playerId, { tag: "target", note: "my secret note" } as never]])}
        onChooseSlot={() => undefined}
        onRetry={() => undefined}
      />,
    );
    // Hidden below 1024 px, and this window has no width to speak of.
    const opener = screen.getByText("Big screen");
    opener.focus();
    fireEvent.click(opener);
    await vi.waitFor(() => expect(document.querySelector("dialog table")).toBeTruthy());
    const dialog = document.querySelector("dialog")!;
    const copy = dialog.cloneNode(true) as HTMLElement;
    for (const style of copy.querySelectorAll("style")) style.remove();
    // The demo draft calls the person's team "Your Team": a team's name is on every board.
    const drawn = (copy.textContent ?? "").replaceAll("Your Team", "");
    expect(drawn).not.toMatch(/\byou\b|\byour\b|best pick|secret|★/i);
    for (const name of advised) if (!made.has(name)) expect(drawn).not.toContain(name);
    expect(dialog.querySelector("[data-mine], [data-next]")).toBeNull();
    expect(dialog.querySelector("[aria-haspopup], .ot-tapname, .otc")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(document.querySelector("dialog")).toBeNull();
    expect(document.activeElement).toBe(opener);
  }, 15_000);
});
