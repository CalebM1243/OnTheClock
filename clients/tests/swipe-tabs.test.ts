import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { onPull, pullAll } from "../src/league/pull-bus";
import { ARMED_PX, GIVE_UP_MS, SHOWN_MS, pullToRefresh } from "../src/league/pull-refresh";
import { COMMIT_PART, EDGE_PX, FLICK, commits, swipeTabs } from "../src/league/swipe-tabs";
import { LATE_MS, TAP_SLIDE_PX, movers, slideIn, takeEnterFrom } from "../src/league/tab-slide";
import { besideOf, placeOf } from "../src/league/thumb";

const WIDTH = 960; // the test window (vitest.config.ts)

/** A League page as LeagueApp draws it: header, tab row, the open tab's parts, bar, foot. */
function page(): { frame: HTMLElement; cards: HTMLElement[] } {
  document.body.replaceChildren();
  const frame = document.createElement("div");
  frame.className = "ots-frame";
  const make = (tag: string, name: string): HTMLElement => {
    const el = document.createElement(tag);
    el.className = name;
    return el;
  };
  const under = make("div", "otl-under");
  under.style.display = "contents";
  const cards = [make("section", "ots-card"), make("section", "ots-card")];
  under.append(...cards);
  frame.append(
    make("header", "ots-header"),
    make("div", "otl-stick"),
    under,
    make("nav", "ot-bar"),
    make("footer", "ot-sitefoot"),
  );
  document.body.append(frame);
  return { frame, cards };
}

let clock = 0;
function touch(el: Element, type: string, x = 0, y = 0, fingers = 1): Event {
  const event = new Event(type, { bubbles: true, cancelable: true });
  const at = { clientX: x, clientY: y };
  const touches = type === "touchend" ? [] : Array.from({ length: fingers }, () => at);
  clock += 16;
  Object.defineProperties(event, { touches: { value: touches }, timeStamp: { value: clock } });
  el.dispatchEvent(event);
  return event;
}

/** A finger down at `from`, moved to `to` in steps, and lifted. */
function drag(el: Element, from: number, to: number, y = 300, steps = 8): void {
  touch(el, "touchstart", from, y);
  for (let i = 1; i <= steps; i++) touch(el, "touchmove", from + ((to - from) * i) / steps, y);
  touch(el, "touchend");
}

function tabs(view: { at: string }) {
  const went: string[] = [];
  return {
    went,
    beside: (step: -1 | 1) => besideOf(view.at, step),
    go: (id: string) => {
      went.push(id);
      view.at = id;
    },
  };
}

describe("the row the League page's tabs lie in", () => {
  it("has the four tabs, then More, then any page opened from More", () => {
    expect(["week", "lineup", "waivers", "trade", "more", "odds"].map((id) => placeOf(id))).toEqual(
      [0, 1, 2, 3, 4, 5],
    );
    expect(placeOf("leagues")).toBe(-1);
  });

  it("leads to the tab beside, and from a page under More back to the list", () => {
    expect(besideOf("week", 1)).toBe("lineup");
    expect(besideOf("week", -1)).toBeNull();
    expect(besideOf("trade", 1)).toBe("more");
    expect(besideOf("more", -1)).toBe("trade");
    expect(besideOf("more", 1)).toBeNull();
    expect(besideOf("luck", -1)).toBe("more");
    expect(besideOf("luck", 1)).toBeNull();
    expect(besideOf("leagues", 1)).toBeNull();
  });
});

describe("letting go of a dragged tab", () => {
  it("opens the next one past a part of the width, or after a flick the same way", () => {
    expect(commits(-WIDTH * COMMIT_PART, 0, WIDTH)).toBe(true);
    expect(commits(-WIDTH * COMMIT_PART + 1, 0, WIDTH)).toBe(false);
    expect(commits(-40, -FLICK, WIDTH)).toBe(true);
    expect(commits(-40, FLICK, WIDTH)).toBe(false); // flicked back
    expect(commits(-10, -FLICK * 3, WIDTH)).toBe(false); // too short to mean it
  });
});

describe("a sideways drag on the League page", () => {
  let made: ReturnType<typeof page>;
  beforeEach(() => {
    made = page();
    takeEnterFrom();
  });

  it("moves what lies under the tab row, and nothing else", () => {
    expect(movers(made.frame)).toEqual(made.cards);
    made.cards[1]!.style.display = "none";
    expect(movers(made.frame)).toEqual([made.cards[0]]);
    made.frame.querySelector(".otl-stick")!.remove();
    expect(movers(made.frame)).toEqual([]);
  });

  it("carries the tab along and opens the one beside it", () => {
    const view = { at: "week" };
    const row = tabs(view);
    const stop = swipeTabs(made.frame, row);
    const card = made.cards[0]!;
    touch(card, "touchstart", 600, 300);
    touch(card, "touchmove", 580, 300);
    const moved = touch(card, "touchmove", 400, 302);
    expect(card.style.translate).toBe("-200px 0");
    expect(Number(card.style.opacity)).toBeLessThan(1);
    expect(made.frame.hasAttribute("data-dragging")).toBe(true);
    expect(moved.defaultPrevented).toBe(true);
    touch(card, "touchmove", 200, 302);
    touch(card, "touchend");
    expect(row.went).toEqual(["lineup"]);
    expect(card.style.translate).toBe("");
    expect(card.style.opacity).toBe("");
    expect(made.frame.hasAttribute("data-dragging")).toBe(false);
    // The next tab starts where the dragged one's far edge was let go.
    expect(takeEnterFrom()).toBe(WIDTH - 400);
    expect(takeEnterFrom()).toBeNull();
    stop();
  });

  it("goes the other way too, and springs back from a short drag", () => {
    const view = { at: "lineup" };
    const row = tabs(view);
    swipeTabs(made.frame, row);
    drag(made.cards[0]!, 300, 700);
    expect(row.went).toEqual(["week"]);
    drag(made.cards[0]!, 600, 560, 300, 20); // 40 px, slowly
    expect(row.went).toEqual(["week"]);
    expect(made.cards[0]!.style.translate).toBe("");
  });

  it("follows at a fifth where the row ends, and opens nothing", () => {
    const view = { at: "week" };
    const row = tabs(view);
    swipeTabs(made.frame, row);
    const card = made.cards[0]!;
    touch(card, "touchstart", 300, 300);
    touch(card, "touchmove", 320, 300);
    touch(card, "touchmove", 800, 300);
    expect(card.style.translate).toBe("100px 0");
    touch(card, "touchend");
    expect(row.went).toEqual([]);
  });

  it("leaves a downward move to the page", () => {
    const view = { at: "week" };
    const row = tabs(view);
    swipeTabs(made.frame, row);
    const card = made.cards[0]!;
    touch(card, "touchstart", 600, 300);
    const down = touch(card, "touchmove", 590, 340);
    touch(card, "touchmove", 200, 400); // and stays the page's until the finger lifts
    touch(card, "touchend");
    expect(down.defaultPrevented).toBe(false);
    expect(card.style.translate).toBe("");
    expect(row.went).toEqual([]);
  });

  it("never takes a touch at the screen's edge, in a field, or with two fingers", () => {
    const view = { at: "lineup" };
    const row = tabs(view);
    swipeTabs(made.frame, row);
    const card = made.cards[0]!;
    drag(card, EDGE_PX - 1, 500);
    drag(card, WIDTH - EDGE_PX + 1, 300);
    const field = document.createElement("input");
    field.type = "search";
    card.append(field);
    drag(field, 600, 200);
    touch(card, "touchstart", 600, 300, 2);
    touch(card, "touchmove", 200, 300, 2);
    touch(card, "touchend");
    expect(row.went).toEqual([]);
    // A tick box is not a field to type in: a drag may start on it.
    const tick = document.createElement("input");
    tick.type = "checkbox";
    card.append(tick);
    drag(tick, 600, 200);
    expect(row.went).toEqual(["waivers"]);
  });

  it("takes nothing while a sheet is open, a bar is stuck to the screen, or nothing may move", () => {
    const view = { at: "lineup" };
    const row = tabs(view);
    swipeTabs(made.frame, { ...row, beside: () => null });
    drag(made.cards[0]!, 600, 200);
    expect(row.went).toEqual([]);

    made = page();
    swipeTabs(made.frame, row);
    const sheet = document.createElement("dialog");
    sheet.setAttribute("open", "");
    document.body.append(sheet);
    drag(made.cards[0]!, 600, 200);
    sheet.remove();
    const bar = document.createElement("div");
    bar.className = "otl-go";
    bar.style.position = "fixed";
    made.cards[0]!.append(bar);
    drag(made.cards[0]!, 600, 200);
    expect(row.went).toEqual([]);
    bar.style.position = "static";
    drag(made.cards[0]!, 600, 200);
    expect(row.went).toEqual(["waivers"]);
  });

  it("settles back when the touch is called off, and stops listening when told", () => {
    const view = { at: "lineup" };
    const row = tabs(view);
    const stop = swipeTabs(made.frame, row);
    const card = made.cards[0]!;
    touch(card, "touchstart", 600, 300);
    touch(card, "touchmove", 580, 300);
    touch(card, "touchmove", 300, 300);
    touch(card, "touchcancel");
    expect(card.style.translate).toBe("");
    expect(made.frame.hasAttribute("data-dragging")).toBe(false);
    stop();
    drag(card, 600, 200);
    expect(row.went).toEqual([]);
  });

  it("switches without moving anything for someone who asked for less motion", () => {
    vi.spyOn(globalThis, "matchMedia").mockReturnValue({ matches: true } as MediaQueryList);
    const view = { at: "week" };
    const row = tabs(view);
    swipeTabs(made.frame, row);
    const card = made.cards[0]!;
    touch(card, "touchstart", 600, 300);
    touch(card, "touchmove", 580, 300);
    touch(card, "touchmove", 200, 300);
    expect(card.style.translate).toBe("");
    touch(card, "touchend");
    expect(row.went).toEqual(["lineup"]);
    expect(made.frame.querySelector(".otl-leaving")).toBeNull();
  });
});

describe("a tab coming in from its side", () => {
  afterEach(() => vi.useRealTimers());

  it("moves each part once, and parts that draw a moment later too", async () => {
    vi.useFakeTimers();
    const { frame, cards } = page();
    const seen: [Element, Keyframe[]][] = [];
    const animate = function (this: Element, frames: Keyframe[]): Animation {
      seen.push([this, frames]);
      return {} as Animation;
    };
    HTMLElement.prototype.animate = animate;
    try {
      const stop = slideIn(frame, 1);
      expect(seen.map(([el]) => el)).toEqual(cards);
      expect(seen[0]![1][0]).toEqual({ translate: `${TAP_SLIDE_PX}px 0`, opacity: 0 });
      const late = document.createElement("section");
      frame.querySelector(".otl-under")!.append(late);
      await Promise.resolve();
      expect(seen.map(([el]) => el)).toEqual([...cards, late]);
      vi.advanceTimersByTime(LATE_MS);
      frame.querySelector(".otl-under")!.append(document.createElement("section"));
      await Promise.resolve();
      expect(seen).toHaveLength(3);
      stop();
      seen.length = 0;
      slideIn(frame, -1, 300);
      expect(seen[0]![1][0]).toEqual({ translate: "-300px 0", opacity: 0 });
    } finally {
      delete (HTMLElement.prototype as { animate?: unknown }).animate;
    }
  });
});

describe("a pull down on the League page", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const pull = (el: Element, by: number): void => {
    touch(el, "touchstart", 200, 100);
    touch(el, "touchmove", 200, 115);
    touch(el, "touchmove", 202, 100 + by);
  };

  it("reads the page again when let go past the mark, and says so", async () => {
    const { frame, cards } = page();
    let asked = 0;
    let answer: () => void = () => undefined;
    const stop = pullToRefresh(
      frame,
      () =>
        new Promise<void>((done) => {
          asked += 1;
          answer = done;
        }),
    );
    pull(cards[0]!, 60);
    const mark = document.querySelector<HTMLElement>(".otl-pull")!;
    expect(mark.getAttribute("data-state")).toBe("pulling");
    expect(mark.style.translate).toBe("0 30px");
    touch(cards[0]!, "touchmove", 200, 100 + ARMED_PX * 2);
    expect(mark.getAttribute("data-state")).toBe("armed");
    touch(cards[0]!, "touchend");
    expect(asked).toBe(1);
    expect(mark.getAttribute("data-state")).toBe("reading");
    expect(mark.textContent).toBe("Reading again");
    // A second pull while reading asks nothing more.
    pull(cards[0]!, 200);
    touch(cards[0]!, "touchend");
    expect(asked).toBe(1);
    answer();
    await vi.advanceTimersByTimeAsync(SHOWN_MS);
    expect(mark.getAttribute("data-state")).toBe("done");
    await vi.advanceTimersByTimeAsync(1000);
    expect(mark.hasAttribute("data-state")).toBe(false);
    expect(mark.textContent).toBe("");
    stop();
    expect(document.querySelector(".otl-pull")).toBeNull();
  });

  it("does nothing for a short pull, a sideways drag, or a page scrolled down", () => {
    const { frame, cards } = page();
    let asked = 0;
    pullToRefresh(frame, () => {
      asked += 1;
      return Promise.resolve();
    });
    pull(cards[0]!, 60);
    touch(cards[0]!, "touchend");
    touch(cards[0]!, "touchstart", 200, 100);
    touch(cards[0]!, "touchmove", 400, 110);
    touch(cards[0]!, "touchmove", 400, 400);
    touch(cards[0]!, "touchend");
    vi.spyOn(globalThis, "scrollY", "get").mockReturnValue(40);
    pull(cards[0]!, 300);
    touch(cards[0]!, "touchend");
    expect(asked).toBe(0);
  });

  it("gives up on answers that never come", async () => {
    const { frame, cards } = page();
    pullToRefresh(frame, () => new Promise(() => undefined));
    pull(cards[0]!, 300);
    touch(cards[0]!, "touchend");
    const mark = document.querySelector<HTMLElement>(".otl-pull")!;
    await vi.advanceTimersByTimeAsync(GIVE_UP_MS);
    expect(mark.getAttribute("data-state")).toBe("done");
  });
});

describe("what a pull reads again", () => {
  it("is every answer listed, until it is taken off; a failed read doesn't stop the rest", async () => {
    expect(await pullAll()).toBe(false);
    const asked: string[] = [];
    const off = onPull(() => {
      asked.push("lineup");
      return Promise.reject(new Error("lost"));
    });
    onPull(() => {
      asked.push("waivers");
      return Promise.resolve();
    })();
    expect(await pullAll()).toBe(true);
    expect(asked).toEqual(["lineup"]);
    off();
    expect(await pullAll()).toBe(false);
  });
});
