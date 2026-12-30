/** The tier buttons of the Board: a jump the browser drops half way still arrives. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Tier } from "../src/board/model";
import { TierStrip, tierHeadId } from "../src/board/TierStrip";

const tier = (number: number): Tier =>
  ({ number, players: [{ playerId: `p${number}`, value: 9 }] }) as unknown as Tier;

/** Opens the strip with a heading `top` px down the screen; `glides` moves it when asked. */
function open(top: number, glides: boolean): { calls: unknown[] } {
  const calls: unknown[] = [];
  render(
    <div>
      <TierStrip tiers={[tier(1), tier(2)]} />
      <h3 id={tierHeadId(2)} tabIndex={-1}>
        Tier 2
      </h3>
    </div>,
  );
  const head = document.getElementById(tierHeadId(2)) as HTMLElement;
  let at = top;
  head.getBoundingClientRect = () => ({ top: at }) as DOMRect;
  head.scrollIntoView = (how) => {
    const { behavior } = how as ScrollIntoViewOptions;
    calls.push(behavior);
    if (glides || behavior === "instant") at = 70;
  };
  return { calls };
}
const jump = (): void => void fireEvent.click(screen.getByRole("button", { name: /^Tier 2,/ }));

describe("a jump to a tier", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.useRealTimers();
    cleanup();
  });

  it("goes there at once when the browser drops the glide", () => {
    const { calls } = open(-594, false);
    jump();
    vi.advanceTimersByTime(1000);
    expect(calls).toEqual(["smooth", "instant"]);
  });

  it("asks once when the glide arrives", () => {
    const { calls } = open(-594, true);
    jump();
    vi.advanceTimersByTime(5000);
    expect(calls).toEqual(["smooth"]);
  });

  it("leaves the page alone once the person scrolls", () => {
    const { calls } = open(-594, false);
    jump();
    window.dispatchEvent(new Event("touchstart"));
    vi.advanceTimersByTime(5000);
    expect(calls).toEqual(["smooth"]);
  });
});
