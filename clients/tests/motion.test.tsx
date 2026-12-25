/** The movement that shows what changed: only on a change, only opacity and transform, and
 * none for a device that asks for less motion. */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { SETTLE, useMove } from "../src/ui/motion";

let moved: { readonly what: string; readonly ms: number }[] = [];

beforeEach(() => {
  moved = [];
  Element.prototype.animate = function (this: Element, _: unknown, how: unknown) {
    moved.push({ what: this.textContent ?? "", ms: (how as { duration: number }).duration });
    return {} as Animation;
  };
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(Element.prototype, "animate");
});

function Cell({ words, frames = SETTLE }: { words: string; frames?: Keyframe[] | null }) {
  return <p ref={useMove<HTMLParagraphElement>(words, frames)}>{words}</p>;
}

it("moves when the value changes, not when the page opens or draws again", () => {
  const { rerender } = render(<Cell words="Hall" />);
  rerender(<Cell words="Hall" />);
  expect(moved).toEqual([]);
  rerender(<Cell words="Nabers" />);
  expect(moved).toEqual([{ what: "Nabers", ms: 200 }]);
});

it("has nothing to say for a change that is not worth a look", () => {
  const { rerender } = render(<Cell words="Hall" frames={null} />);
  rerender(<Cell words="Nabers" frames={null} />);
  expect(moved).toEqual([]);
});

it("lays nothing out again", () => {
  const touched = SETTLE.flatMap((frame) => Object.keys(frame));
  expect(touched.sort()).toEqual(["opacity", "transform"]);
});

it("is off for a device that asks for less motion", () => {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("reduce") }));
  const { rerender } = render(<Cell words="Hall" />);
  rerender(<Cell words="Nabers" />);
  expect(moved).toEqual([]);
});
