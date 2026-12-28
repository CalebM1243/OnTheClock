// With own-window-a: the two may run one after the other in one worker (#2342). Each has a
// window of its own, and what one puts on the window's classes is taken off again.
// @vitest-environment happy-dom
import { expect, it } from "vitest";

const left = (): boolean[] => ["otcLeft" in window, "otcLeft" in HTMLElement.prototype];

it("gets a window and classes nothing was left on", () => {
  expect(left()).toEqual([false, false]);
  Object.assign(window, { otcLeft: "b" });
  Object.assign(HTMLElement.prototype, { otcLeft: "b" });
});
