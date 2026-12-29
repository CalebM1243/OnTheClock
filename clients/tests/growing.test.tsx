import { act, cleanup, render } from "@testing-library/preact";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { screenful, useGrowing } from "../src/ui/growing";

/** What the test window holds (ui/growing.ts). */
const AT_ONCE = screenful(window.innerWidth, window.innerHeight);

let seen: number[] = [];
function List(props: { readonly list: string; readonly total: number }) {
  seen.push(useGrowing(props.list, props.total));
  return null;
}
const settle = (): void => {
  for (let piece = 0; piece < 40; piece += 1) void act(() => void vi.runAllTimers());
};

beforeEach(() => {
  vi.useFakeTimers();
  seen = [];
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

it("draws a screenful with the tap and all of it a moment later", () => {
  render(<List list="all" total={300} />);
  expect(seen).toEqual([AT_ONCE]);
  settle();
  expect(seen.at(-1)).toBeGreaterThanOrEqual(300);
});

it("starts over for another list, and does not wait for a short one", () => {
  const { rerender } = render(<List list="all" total={300} />);
  settle();
  seen = [];
  rerender(<List list="RB" total={30} />);
  settle();
  expect(seen).toEqual([AT_ONCE]);
});
