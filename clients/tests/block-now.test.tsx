/** The auction's block card stays in sight while looking someone up (#1497), and the
 * words for a player who adds nothing while a spot is open (#1510). */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { buildView, type PanelView } from "../src/core/view";
import { Panel } from "../src/ui/Panel";
import { NOW, auctionOption, auctionState } from "./helpers";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** A stand-in that lets a test say how much of the watched part is in view. */
function watched() {
  const seen: ((ratio: number) => void)[] = [];
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(tell: (entries: { intersectionRatio: number }[]) => void) {
        seen.push((ratio) => tell([{ intersectionRatio: ratio }]));
      }
      observe() {}
      disconnect() {}
    },
  );
  return (ratio: number): void => {
    void act(() => seen.at(-1)!(ratio));
  };
}

function state(
  change: {
    bid?: number;
    bidder?: number;
    endsIn?: number;
    player?: string;
    open?: Record<string, number>;
    /** The most the person's team can bid now. */
    most?: number;
    options?: ReturnType<typeof auctionOption>[];
    none?: boolean;
    nominating?: number;
  } = {},
) {
  const base = auctionState(change.options ? { options: change.options, onBlock: null } : {});
  const live = structuredClone(base.live!) as any;
  for (const team of live.snapshot.teams) {
    if (change.open) team.openSlots = change.open;
    if (change.most !== undefined) team.maxBid = change.most;
  }
  const block = change.none
    ? null
    : {
        playerId: change.player ?? "a1",
        bid: change.bid ?? 1,
        bidderSlot: change.bidder ?? 2,
        nominatorSlot: 2,
        endsAt: NOW + (change.endsIn ?? 30_000),
      };
  const news = { block, at: NOW, nominatingSlot: change.nominating ?? null };
  return { ...base, live, block: news as any };
}

const view = (change: Parameters<typeof state>[0] = {}): PanelView =>
  buildView(state(change), 7, NOW);

const panel = (shown: PanelView) => <Panel view={shown} onChooseSlot={vi.fn()} onRetry={vi.fn()} />;

const line = (): HTMLElement | null => document.querySelector(".otc-now");
const said = (): string => line()?.textContent ?? "";

describe("the header while the block card is out of view", () => {
  it("is as it was while the card is in view", () => {
    const see = watched();
    render(panel(view()));
    see(1);
    expect(line()).toBeNull();
  });

  it("says the player, the bid, the limit and the time once the card has left", () => {
    const see = watched();
    render(panel(view()));
    see(0);
    expect(said()).toBe("Player a1$1· bid up to $600:30");
    // The last sale keeps its room under it, so the header keeps its height.
    expect(document.querySelector(".otc-clock-sub")).not.toBeNull();
    expect(line()!.closest("[aria-live], [role=status]")).toBeNull();
    see(1);
    expect(line()).toBeNull();
  });

  it("follows a new player, a lead and a let go, and marks the last seconds", () => {
    const see = watched();
    const { rerender } = render(panel(view()));
    see(0);
    rerender(panel(view({ player: "a2", bidder: 7, bid: 9, endsIn: 8_000 })));
    expect(said()).toBe("Player a2$9· you lead0:08");
    expect(document.querySelector(".otc-now-time")?.getAttribute("data-low")).toBe("true");
    rerender(panel(view({ bid: 70 })));
    expect(said()).toContain("· let go");
  });

  it("says nothing with nobody on the block, or on the person's turn to nominate", () => {
    const see = watched();
    const { rerender } = render(panel(view()));
    see(0);
    rerender(panel(view({ none: true })));
    expect(line()).toBeNull();
    rerender(panel(view({ none: true, nominating: 7 })));
    expect(line()).toBeNull();
  });

  it("is left out where the browser can't watch", () => {
    render(panel(view()));
    expect(line()).toBeNull();
  });

  it("goes back to the card on a tap, from another tab too", () => {
    watched();
    const scrolled = vi.fn();
    HTMLElement.prototype.scrollIntoView = scrolled;
    render(panel(view()));
    fireEvent.click(screen.getByRole("tab", { name: "Opponents" }));
    expect(said()).toContain("bid up to");
    fireEvent.click(line()!);
    expect(screen.getByRole("tab", { name: "Advice" }).getAttribute("aria-selected")).toBe("true");
    expect(scrolled).toHaveBeenCalled();
  });
});

describe("a player who adds nothing", () => {
  const nothing = [auctionOption("a1", 0, 1, 0)];
  const verdict = (change: Parameters<typeof state>[0]) => {
    const block = view({ options: nothing, ...change }).advice.auction!.onBlock!;
    return [block.headline, block.detail];
  };

  it("says what is meant while a spot he could start in is open", () => {
    expect(verdict({ open: { RB: 1, BN: 3 }, most: 1 })).toEqual([
      "No need to bid",
      "No better than a free agent. You still need an RB.",
    ]);
    expect(verdict({ open: { FLEX: 1 }, most: 128 })).toEqual([
      "No need to bid",
      "No better than a free agent. You still need a FLEX, and $2 is fine if you like him.",
    ]);
  });

  it("names the bid that would come next, not the one another team holds", () => {
    const options = [{ ...auctionOption("a1", 0, 1, 0), position: "LB" as never }];
    const linebacker = (bid: number, most: number) =>
      verdict({ options, open: { IDP_FLEX: 1 }, bid, most })[1];
    expect(linebacker(0, 1)).toMatch(/You still need an IDP.*, and \$1 is fine if you like him\.$/);
    expect(linebacker(1, 2)).toContain("$2 is fine");
    expect(linebacker(1, 1)).not.toContain("fine");
  });

  it("offers no dollar once the bid is past it", () => {
    expect(verdict({ open: { RB: 1 }, bid: 3 })[1]).toBe(
      "No better than a free agent. You still need an RB.",
    );
  });

  it("calls a defense it", () => {
    const defense = [{ ...auctionOption("a1", 0, 1, 0), position: "DEF" as never }];
    expect(verdict({ options: defense, open: { DEF: 1 } })[1]).toContain("if you like it.");
  });

  it("keeps the old words with no open spot, and leaves a lead alone", () => {
    expect(verdict({ open: { QB: 1, BN: 2 } })).toEqual(["Let go", "He adds nothing to your team"]);
    expect(verdict({ open: { RB: 1 }, bidder: 7 })[0]).toBe("You lead at $1");
  });
});
