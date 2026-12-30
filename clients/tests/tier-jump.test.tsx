/** The jump to a tier ends at its heading, also where Safari's smooth scroll stops past it. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Tier } from "../src/board/model";
import { TierStrip, tierHeadId } from "../src/board/TierStrip";

const tier = (number: number): Tier =>
  ({ number, players: [{ playerId: `p${number}`, value: 100 / number }] }) as unknown as Tier;

let top: number;
let jumps: (string | undefined)[];

beforeEach(() => {
  vi.useFakeTimers();
  top = 900;
  jumps = [];
  render(
    <div>
      <TierStrip tiers={[tier(1), tier(2)]} />
      <h3 id={tierHeadId(2)} tabIndex={-1}>
        Tier 2
      </h3>
    </div>,
  );
  const head = document.getElementById(tierHeadId(2))!;
  head.getBoundingClientRect = () => ({ top }) as DOMRect;
  head.scrollIntoView = (how) => {
    const behavior = (how as ScrollIntoViewOptions).behavior;
    jumps.push(behavior);
    // The smooth scroll stops past the heading; the instant one lands.
    top = behavior === "instant" ? 60 : -594;
  };
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const press = (): void => {
  fireEvent.click(screen.getByRole("button", { name: "Tier 2, 1 player" }));
};

it("puts the heading in its place once the page stands still", () => {
  press();
  expect(jumps).toEqual(["smooth"]);
  vi.advanceTimersByTime(400);
  expect(jumps).toEqual(["smooth", "instant"]);
  expect(top).toBe(60);
  vi.advanceTimersByTime(5000);
  expect(jumps).toHaveLength(2);
});

it("waits while the page still moves, and stops watching after three seconds", () => {
  press();
  for (let i = 0; i < 25; i += 1) {
    top -= 1;
    vi.advanceTimersByTime(100);
  }
  expect(jumps).toEqual(["smooth"]);
  for (let i = 0; i < 10; i += 1) {
    top -= 1;
    vi.advanceTimersByTime(100);
  }
  vi.advanceTimersByTime(2000);
  expect(jumps).toEqual(["smooth"]);
});

it.each(["touchstart", "wheel", "keydown", "pointerdown"])(
  "leaves the page alone once the person takes over (%s)",
  (hand) => {
    press();
    window.dispatchEvent(new Event(hand));
    vi.advanceTimersByTime(4000);
    expect(jumps).toEqual(["smooth"]);
  },
);
