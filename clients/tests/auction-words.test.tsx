/** An auction sells (#1631): the line that says the advice is behind, and where it stands. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DraftState } from "../src/core/state";
import { buildView } from "../src/core/view";
import { Panel } from "../src/ui/Panel";
import { auctionState, demoState, NOW } from "./helpers";

afterEach(cleanup);

/** The auction with this much news of the block. */
function auction(playerId: string | null, nominating: number | null = null): DraftState {
  const block =
    playerId === null
      ? null
      : { playerId, bid: 1, bidderSlot: 2, nominatorSlot: 2, endsAt: NOW + 30_000 };
  const news = { block, at: NOW, nominatingSlot: nominating };
  return { ...auctionState(), block: news };
}

/** A pick or sale has come in that the advice is not for yet. */
function behind(state: DraftState): DraftState {
  const live = structuredClone(state.live!) as any;
  live.snapshot.version = (live.snapshot.version as number) + 1;
  return { ...state, live };
}

const show = (state: DraftState, slot = 7) =>
  render(<Panel view={buildView(state, slot, NOW)} onChooseSlot={vi.fn()} onRetry={vi.fn()} />);

describe("an auction", () => {
  it("says sale, under the player on the block", () => {
    show(behind(auction("a1")));
    const line = screen.getByText("Updating for the latest sale…");
    expect(line.getAttribute("data-under")).toBe("card");
    expect(line.previousElementSibling?.getAttribute("aria-label")).toBe("On the block");
    expect(screen.queryByText("Updating for the latest pick…")).toBeNull();
    expect(screen.getAllByText(/Updating for the latest/)).toHaveLength(1);
  });

  it("puts it under the players to put up on your turn to nominate", () => {
    show(behind(auction(null, 7)));
    const line = screen.getByText("Updating for the latest sale…");
    expect(line.previousElementSibling?.getAttribute("aria-label")).toBe("Players to nominate");
  });

  it("has the line at the top when neither card leads", () => {
    show(behind(auction(null, 2)));
    const line = screen.getByText("Updating for the latest sale…");
    expect(line.getAttribute("data-under")).toBeNull();
  });
});

describe("a snake league", () => {
  it("shows none of the auction's words", () => {
    show(behind(demoState({ picksMade: 29 })));
    expect(screen.getByText("Updating for the latest pick…").getAttribute("data-under")).toBeNull();
    expect(document.body.textContent).not.toContain("latest sale");
  });
});
