import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { type DraftState, DraftStore } from "../src/core/state";
import { buildView } from "../src/core/view";
import { demoMessages } from "../src/demo/scenario";
import { openPractice } from "../src/dashboard/app";
import { LivePanel } from "../src/ui/LivePanel";
import { NOW, auctionState, demo, demoState } from "./helpers";

afterEach(cleanup);

/** The demo state with its board behind (the platform feed went quiet). */
function behind(state: DraftState = demoState()): DraftState {
  const live = structuredClone(state.live!);
  return { ...state, live: { ...live, snapshot: { ...live.snapshot, stale: true } } };
}

describe("the offer to go on by hand", () => {
  it("is made for a snake board that is behind, naming the draft and the team", () => {
    const state = behind();
    const view = buildView(state, 7, NOW);
    expect(view.boardBehind).toBe(true);
    expect(view.byHand).toEqual({ draftId: state.live!.snapshot.context.draftId, slot: 7 });
  });

  it("is not made while the board is live, or with no team chosen, or when it is over", () => {
    expect(buildView(demoState(), 7, NOW).byHand).toBeNull();
    expect(buildView(behind(), null, NOW).byHand).toBeNull();
    const over = behind();
    const done = { ...over.live!, snapshot: { ...over.live!.snapshot, status: "complete" } };
    expect(buildView({ ...over, live: done as typeof over.live }, 7, NOW).byHand).toBeNull();
  });

  it("is made for an auction and for a draft with keepers too", () => {
    expect(buildView(behind(auctionState()), 7, NOW).byHand).not.toBeNull();
    const state = behind();
    const live = structuredClone(state.live!) as any;
    live.snapshot.context.keepers = [{ managerId: "m1", playerPlatformId: "1", round: 3 }];
    live.snapshot.picks[0].isKeeper = true;
    expect(buildView({ ...state, live }, 7, NOW).byHand).not.toBeNull();
  });
});

/** A second of the panel's clock. */
async function tick(): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(1000);
  });
}

function store(stale: boolean): DraftStore {
  const made = new DraftStore();
  for (const message of demoMessages(demo())) {
    const live = message.type === "live" && stale;
    made.dispatch({
      kind: "message",
      message: live ? { ...message, snapshot: { ...message.snapshot, stale: true } } : message,
    });
  }
  return made;
}

describe("the Go on by hand button", () => {
  const offer = (): HTMLElement | null => screen.queryByTestId("by-hand-offer");

  it("shows only after the board has been behind for 20 seconds, and hands over the ask", async () => {
    vi.useFakeTimers();
    try {
      let now = NOW;
      const onGoByHand = vi.fn();
      render(
        <LivePanel
          store={store(true)}
          slot={7}
          now={() => now}
          onChooseSlot={() => undefined}
          onRetry={() => undefined}
          onGoByHand={onGoByHand}
          initialTab="advice"
        />,
      );
      expect(offer()).toBeNull(); // just fell behind
      for (const seconds of [10, 19]) {
        now = NOW + seconds * 1000;
        await tick();
        expect(offer()).toBeNull();
      }
      now = NOW + 20_000;
      await tick();
      expect(offer()).not.toBeNull();
      fireEvent.click(screen.getByRole("button", { name: "Go on by hand" }));
      expect(onGoByHand).toHaveBeenCalledOnce();
      expect(onGoByHand.mock.calls[0]?.[0]).toMatchObject({ slot: 7 });
    } finally {
      vi.useRealTimers();
    }
  });

  it("is not there while the board is live, however long it has been open", async () => {
    vi.useFakeTimers();
    try {
      let now = NOW;
      render(
        <LivePanel
          store={store(false)}
          slot={7}
          now={() => now}
          onChooseSlot={() => undefined}
          onRetry={() => undefined}
          onGoByHand={() => undefined}
          initialTab="advice"
        />,
      );
      now = NOW + 120_000;
      await tick();
      expect(offer()).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("is not drawn where nothing can open the Practice page", async () => {
    vi.useFakeTimers();
    try {
      let now = NOW;
      render(
        <LivePanel
          store={store(true)}
          slot={7}
          now={() => now}
          onChooseSlot={() => undefined}
          onRetry={() => undefined}
          initialTab="advice"
        />,
      );
      now = NOW + 60_000;
      await tick();
      expect(offer()).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("starts counting again from nothing each time the board falls behind", async () => {
    vi.useFakeTimers();
    try {
      let now = NOW;
      const panel = (stale: boolean) => (
        <LivePanel
          store={store(stale)}
          slot={7}
          now={() => now}
          onChooseSlot={() => undefined}
          onRetry={() => undefined}
          onGoByHand={() => undefined}
          initialTab="advice"
        />
      );
      const shown = render(panel(true));
      now = NOW + 15_000;
      await tick();
      expect(offer()).toBeNull();
      shown.rerender(panel(false)); // live again
      now = NOW + 16_000;
      await tick();
      shown.rerender(panel(true)); // behind again, for 10 seconds only
      now = NOW + 26_000;
      await tick();
      expect(offer()).toBeNull();
      now = NOW + 40_000;
      await tick();
      expect(offer()).not.toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("says the first tab holds the picks entered so far once it has been pressed", async () => {
    vi.useFakeTimers();
    try {
      let now = NOW;
      const onGoByHand = vi.fn();
      render(
        <LivePanel
          store={store(true)}
          slot={7}
          now={() => now}
          onChooseSlot={() => undefined}
          onRetry={() => undefined}
          onGoByHand={onGoByHand}
          initialTab="advice"
        />,
      );
      now = NOW + 21_000;
      await tick();
      fireEvent.click(screen.getByRole("button", { name: "Go on by hand" }));
      expect(offer()?.textContent).toContain("holds what you enter");
      fireEvent.click(screen.getByRole("button", { name: "Open another copy" }));
      expect(onGoByHand).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("in an auction", () => {
  it("draws the button once the board has stayed behind", async () => {
    vi.useFakeTimers();
    try {
      let now = NOW;
      const made = new DraftStore();
      const live = behind(auctionState()).live!;
      made.dispatch({ kind: "message", message: { type: "live", ...live } as never });
      render(
        <LivePanel
          store={made}
          slot={7}
          now={() => now}
          onChooseSlot={() => undefined}
          onRetry={() => undefined}
          onGoByHand={() => undefined}
          initialTab="advice"
        />,
      );
      now = NOW + 21_000;
      await tick();
      expect(screen.queryByTestId("by-hand-offer")).not.toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("opening the Practice page from the phone page", () => {
  it("puts the draft and the team in the opened address, in a new tab", () => {
    const open = vi.spyOn(window, "open").mockReturnValue(null);
    try {
      openPractice({ draftId: "1180000000000000990", slot: 7 });
      expect(open).toHaveBeenCalledOnce();
      const [address, target] = open.mock.calls[0] ?? [];
      expect(String(address)).toBe("practice/?from=1180000000000000990&slot=7");
      expect(target).toBe("_blank");
    } finally {
      open.mockRestore();
    }
  });
});
