/** A big monitor: the board beside the advice and the person's team, and no Board tab. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DraftState, DraftStore } from "../src/core/state";
import { liveBoard } from "../src/dashboard/live-board";
import { LivePanel } from "../src/ui/LivePanel";
import { demoState, NOW } from "./helpers";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** A window of `width` by 1000 px that can be made another size. */
function screenOf(width: number) {
  let now = width;
  const heard = new Set<() => void>();
  vi.stubGlobal("matchMedia", (query: string) => ({
    get matches() {
      const least = Number(/min-width: (\d+)px/.exec(query)?.[1] ?? Infinity);
      return now >= least;
    },
    addEventListener: (_: string, on: () => void) => heard.add(on),
    removeEventListener: (_: string, on: () => void) => heard.delete(on),
  }));
  return (next: number) => {
    now = next;
    void act(() => heard.forEach((on) => on()));
  };
}

function show(state: DraftState, page = true) {
  const store = { state, subscribe: () => () => undefined } as unknown as DraftStore;
  const none = () => undefined;
  return render(
    <LivePanel
      store={store}
      slot={7}
      wholePage
      onChooseSlot={none}
      onRetry={none}
      now={() => NOW}
      {...(page ? { board: liveBoard } : {})}
    />,
  );
}

const panel = () => document.querySelector<HTMLElement>(".otc")!;
const boardTab = () => screen.queryByRole("tab", { name: "Board" });

describe("a big monitor", () => {
  it("holds the board, the advice and the team at once, from 1680 px wide", async () => {
    screenOf(1920);
    show(demoState({ picksMade: 26 }));
    expect(panel().dataset.board).toBe("");
    expect(boardTab()).toBeNull();
    expect(await screen.findByRole("region", { name: "Draft board" })).toBeTruthy();
    expect(document.querySelector(".otc-board-col .otc-rail-turns")).not.toBeNull();
    expect(document.querySelector(".otc-rail-team")).not.toBeNull();
  });

  it("goes back to tabs when the window is made smaller, on the tab chosen before", () => {
    const resize = screenOf(1440);
    show(demoState({ picksMade: 26 }));
    expect(panel().dataset.board).toBeUndefined();
    fireEvent.click(screen.getByRole("tab", { name: "Who lasts" }));
    resize(1920);
    expect(panel().dataset.board).toBe("");
    resize(1300);
    expect(panel().dataset.board).toBeUndefined();
    expect(boardTab()).not.toBeNull();
    expect(screen.getByRole("tab", { name: "Who lasts" }).getAttribute("aria-selected")).toBe(
      "true",
    );
  });

  it("keeps the usual two columns for an auction and for a page without a board", () => {
    screenOf(1920);
    const state = demoState({ picksMade: 26 });
    const { snapshot } = state.live!;
    const sale = {
      ...state,
      live: {
        ...state.live!,
        snapshot: {
          ...snapshot,
          context: {
            ...snapshot.context,
            settings: { ...snapshot.context.settings, draftType: "auction" as const },
          },
        },
      },
    };
    show(sale);
    expect(panel().dataset.board).toBeUndefined();
    cleanup();
    show(state, false);
    expect(panel().dataset.board).toBeUndefined();
    expect(panel().dataset.rails).toBe("both");
  });
});
