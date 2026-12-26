/** Looking someone up in an auction on a phone (#1572): the box in use is scrolled to the
 * top, can be closed, and keeps its words through a sale. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { buildView } from "../src/core/view";
import { Panel } from "../src/ui/Panel";
import { NOW, auctionState } from "./helpers";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function onBlock(player: string) {
  const base = auctionState({ onBlock: null });
  const block = { playerId: player, bid: 1, bidderSlot: 2, nominatorSlot: 2, endsAt: NOW + 30_000 };
  return buildView({ ...base, block: { block, at: NOW } }, 7, NOW);
}

const panel = (player = "a1") => (
  <Panel view={onBlock(player)} onChooseSlot={vi.fn()} onRetry={vi.fn()} />
);

const screenIs = (phone: boolean) =>
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: phone && query === "(max-width: 600px)",
    addEventListener() {},
    removeEventListener() {},
  }));

function scrolled() {
  const to: string[] = [];
  Element.prototype.scrollIntoView = function (this: Element) {
    to.push(this.className);
  };
  return to;
}

const box = () => screen.getByRole<HTMLInputElement>("searchbox");
const sheet = () => box().closest(".otc-fade")!;
const close = () => screen.queryByRole("button", { name: "Close" });

describe("the auction's finder", () => {
  it("is scrolled to the top on a phone once used, stays in place, and closes", () => {
    screenIs(true);
    const to = scrolled();
    render(panel());
    const before = box();
    expect(to).toEqual([]);
    fireEvent.focus(before);
    expect(to).toEqual(["otc-finder"]);
    fireEvent.input(before, { target: { value: "a" } });
    expect(box()).toBe(before); // never moved: a phone's keyboard stays up
    expect(sheet().getAttribute("data-open")).toBe("true");
    fireEvent.click(close()!);
    expect(box().value).toBe("");
    expect(sheet().hasAttribute("data-open")).toBe(false);
    expect(close()).toBeNull();
    expect(to.at(-1)).toBe("otc-fade"); // back to the card
  });

  it("keeps the words and goes to the box again when the player on the block changes", () => {
    screenIs(true);
    const to = scrolled();
    const { rerender } = render(panel());
    fireEvent.focus(box());
    fireEvent.input(box(), { target: { value: "a" } });
    const times = to.length;
    void act(() => rerender(panel("a2")));
    expect(box().value).toBe("a");
    expect(to.length).toBe(times + 1);
    expect(to.at(-1)).toBe("otc-finder");
  });

  it("brings what it found into sight on a wide screen, the box staying in view", () => {
    screenIs(false);
    const to = scrolled();
    render(panel());
    fireEvent.focus(box());
    expect(to).toEqual([]);
    fireEvent.input(box(), { target: { value: "a" } });
    expect(to).toEqual([expect.stringContaining("otc-row"), "otc-finder"]);
    fireEvent.input(box(), { target: { value: "ab" } });
    expect(to).toHaveLength(2); // once, not at every letter
    expect(close()).toBeNull();
  });
});
