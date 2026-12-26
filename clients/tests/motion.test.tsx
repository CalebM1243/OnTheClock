/** The movements that show what changed: only on a change, only opacity and transform, and
 * none for a device that asks for less motion. */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { BEAT, RISE, SETTLE, useMove, useSlide } from "../src/ui/motion";

interface Moved {
  readonly what: string;
  readonly frames: Keyframe[];
  readonly ms: number;
}

let moved: Moved[] = [];
/** Where each row stands: its place in the list, 50 px a row. */
const ROW = 50;

beforeEach(() => {
  moved = [];
  Element.prototype.animate = function (this: Element, frames: Keyframe[], how: unknown) {
    const { duration } = how as { duration: number };
    moved.push({ what: this.textContent ?? "", frames, ms: duration });
    return {} as Animation;
  };
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    const row = this instanceof HTMLLIElement;
    const top = row ? [...(this.parentElement?.children ?? [])].indexOf(this) * ROW : 0;
    return { top } as DOMRect;
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(Element.prototype, "animate");
});

function Clock({ words, frames = RISE }: { words: string; frames?: Keyframe[] | null }) {
  return <p ref={useMove<HTMLParagraphElement>(words, frames)}>{words}</p>;
}

function List(props: { names: readonly string[]; order?: string | null; heading?: string }) {
  const { names, order, heading } = props;
  const list = useSlide<HTMLUListElement>(order === undefined ? names.join() : order);
  return (
    <ul ref={list}>
      {heading === undefined ? null : <li>{heading}</li>}
      {names.map((name) => (
        <li key={name} data-row>
          {name}
        </li>
      ))}
    </ul>
  );
}

const what = () => moved.map((one) => one.what);

describe("a change in its place", () => {
  it("moves when the words change, not when the page opens or draws again", () => {
    const { rerender } = render(<Clock words="You're up in 4 picks" />);
    rerender(<Clock words="You're up in 4 picks" />);
    expect(moved).toEqual([]);
    rerender(<Clock words="You're up in 3 picks" />);
    expect(what()).toEqual(["You're up in 3 picks"]);
  });

  it("has nothing to say for a change that is not worth a look", () => {
    const { rerender } = render(<Clock words="0:42" frames={null} />);
    rerender(<Clock words="0:41" frames={null} />);
    expect(moved).toEqual([]);
  });
});

describe("a list whose rows change", () => {
  /** The rows that moved, each with how far (the list itself is cut at its edges). */
  const slid = () =>
    moved
      .filter((one) => "transform" in (one.frames[0] ?? {}))
      .map((one) => `${one.what} ${String(one.frames[0]?.transform)}`);

  it("moves everything under the player taken up as one block, the new row with it", () => {
    const { rerender } = render(<List names={["Bowers", "Wilson", "Nabers", "Hall"]} />);
    rerender(<List names={["Bowers", "Nabers", "Hall", "Walker"]} />);
    const by = `translateY(${ROW}px)`;
    expect(slid()).toEqual([`Nabers ${by}`, `Hall ${by}`, `Walker ${by}`]);
    expect(moved[0]?.frames).toEqual([{ clipPath: "inset(0)" }, { clipPath: "inset(0)" }]);
  });

  it("moves the picks down as one block when the latest comes in on top", () => {
    const { rerender } = render(<List names={["3.02", "3.01"]} />);
    rerender(<List names={["3.03", "3.02", "3.01"]} />);
    const by = `translateY(${-ROW}px)`;
    expect(slid()).toEqual([`3.03 ${by}`, `3.02 ${by}`, `3.01 ${by}`]);
  });

  it("does not send rows down through a heading in the list", () => {
    const { rerender } = render(<List names={["Hall"]} heading="Other options" />);
    rerender(<List names={["Wilson", "Hall"]} heading="Other options" />);
    expect(moved).toEqual([]);
  });

  it("moves nothing when the rows that stay keep their places", () => {
    const { rerender } = render(<List names={["Wilson", "Nabers"]} />);
    rerender(<List names={["Wilson", "Nabers", "Hall"]} />);
    expect(moved).toEqual([]);
  });

  it("does not play for a list changed for another one", () => {
    const { rerender } = render(<List names={["Wilson", "Nabers"]} />);
    rerender(<List names={["Allen", "Burrow"]} />);
    expect(moved).toEqual([]);
  });

  it("does not play when so much changed that it would be a scroll", () => {
    vi.stubGlobal("innerHeight", ROW * 3);
    const { rerender } = render(<List names={["A", "B", "C"]} />);
    rerender(<List names={["C"]} />);
    expect(moved).toEqual([]);
  });

  it("does not play while the list is being searched, nor as the search ends", () => {
    const { rerender } = render(<List names={["Wilson", "Nabers", "Hall"]} />);
    rerender(<List names={["Hall"]} order={null} />);
    rerender(<List names={["Wilson", "Nabers", "Hall"]} />);
    expect(moved).toEqual([]);
  });

  it("leaves alone what stays below the screen", () => {
    vi.stubGlobal("innerHeight", ROW * 2.5);
    const { rerender } = render(<List names={["A", "B", "C", "D", "E", "F"]} />);
    rerender(<List names={["B", "C", "D", "E", "F"]} />);
    expect(slid().map((one) => one[0])).toEqual(["B", "C", "D"]);
  });
});

describe("a page whose list got shorter", () => {
  /** Two lists in one card, with a button under the first, and a card after. Everything is as
   * tall as what is in it, a row 50 px, like on a page. */
  const Page = ({ first, second }: { first: readonly string[]; second: readonly string[] }) => {
    const all = useSlide<HTMLDivElement>([...first, ...second].join(), true);
    const rows = (names: readonly string[]) => (
      <ul>
        {names.map((name) => (
          <li key={name} data-row>
            {name}
          </li>
        ))}
      </ul>
    );
    return (
      <main>
        <div ref={all} style={{ backgroundColor: "rgb(1, 2, 3)" }}>
          {first.length > 0 && rows(first)}
          <button type="button">Go</button>
          {rows(second)}
        </div>
        <aside>After</aside>
      </main>
    );
  };
  let scrolled = 0;

  beforeEach(() => {
    scrolled = 0;
    const height = (el: Element): number =>
      el.children.length === 0 && el.tagName !== "UL"
        ? ROW
        : [...el.children].reduce((sum, child) => sum + height(child), 0);
    const top = (el: Element): number => {
      if (el.parentElement === null || el === document.body) return -scrolled;
      const before = [...el.parentElement.children].slice(
        0,
        [...el.parentElement.children].indexOf(el),
      );
      return top(el.parentElement) + before.reduce((sum, one) => sum + height(one), 0);
    };
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (
      this: Element,
    ) {
      return { top: top(this), height: height(this) } as DOMRect;
    });
  });

  const slid = () =>
    moved.map((one) => `${one.what} ${String(Object.values(one.frames[0] ?? {})[0])}`);

  it("carries everything under the row that went up together, its card keeping its color", () => {
    const { rerender } = render(<Page first={["A", "B"]} second={["C"]} />);
    rerender(<Page first={["B"]} second={["C"]} />);
    expect(slid().sort()).toEqual([
      "After translateY(50px)",
      "B translateY(50px)",
      "BGoC 0 50px 0 rgb(1, 2, 3)",
      "C translateY(50px)",
      "Go translateY(50px)",
    ]);
  });

  it("leaves a button that is stuck to the screen where it is", () => {
    const stuck = document.head.appendChild(document.createElement("style"));
    stuck.textContent = "button { position: sticky; }";
    const { rerender } = render(<Page first={["A", "B"]} second={["C"]} />);
    const tops = vi.mocked(Element.prototype.getBoundingClientRect);
    const real = tops.getMockImplementation();
    tops.mockImplementation(function (this: Element) {
      return this.tagName === "BUTTON" ? new DOMRect(0, 400, 0, ROW) : real!.call(this);
    });
    rerender(<Page first={["B", "C"]} second={["C"]} />);
    moved = [];
    rerender(<Page first={["B"]} second={["C"]} />);
    expect(slid()).toContain("After translateY(50px)");
    expect(slid().filter((one) => one.startsWith("Go"))).toEqual([]);
    stuck.remove();
  });

  it("moves a thing once when rows went from two lists over it", () => {
    const { rerender } = render(<Page first={["A", "B"]} second={["C", "D"]} />);
    rerender(<Page first={["B"]} second={["D"]} />);
    expect(slid()).toContain("After translateY(100px)");
    // The second list is carried by 50 px, and its own row by 50 px more within it.
    expect(slid().filter((one) => one === "D translateY(50px)")).toHaveLength(2);
  });

  it("closes the gap of a list that went altogether", () => {
    const { rerender } = render(<Page first={["A"]} second={["C"]} />);
    rerender(<Page first={[]} second={["C"]} />);
    expect(slid()).toContain("Go translateY(50px)");
  });

  it("leaves what is being read in its place when a row above the screen went", () => {
    const { rerender } = render(<Page first={["A", "B"]} second={["C"]} />);
    scrolled = 60;
    rerender(<Page first={["B"]} second={["C"]} />);
    expect(moved).toEqual([]);
  });
});

describe("every movement", () => {
  it("is over in a fifth of a second and lays nothing out again", () => {
    const { rerender } = render(<List names={["Wilson", "Nabers"]} />);
    rerender(<List names={["Nabers", "Hall"]} />);
    expect(Math.max(...moved.map((one) => one.ms))).toBeLessThanOrEqual(200);
    const frames = [RISE, SETTLE, BEAT, ...moved.map((one) => one.frames)].flat();
    const touched = new Set(frames.flatMap((frame) => Object.keys(frame)));
    expect([...touched].sort()).toEqual(["clipPath", "opacity", "transform"]);
  });

  it("is off for a device that asks for less motion", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("reduce") }));
    const clock = render(<Clock words="0:10" frames={BEAT} />);
    clock.rerender(<Clock words="0:09" frames={BEAT} />);
    const list = render(<List names={["Wilson", "Nabers"]} />);
    list.rerender(<List names={["Nabers"]} />);
    expect(moved).toEqual([]);
  });
});
