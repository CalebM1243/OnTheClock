/**
 * The League page on a phone (issue #1448): the tab row stays in reach, a tab starts at its
 * top, and Back returns to the place left.
 */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { browserTabHistory, type HistoryPage } from "../src/league/tab-history";
import { SCROLL_WAIT_MS, scrollWhenTall, toTabTop } from "../src/league/tab-scroll";
import { TabBar } from "../src/league/TabBar";

let scrolled = 0;
/** How far the page can be scrolled: it grows as answers arrive. */
let tallest = 0;
let grow: (() => void)[] = [];

beforeEach(() => {
  scrolled = 0;
  tallest = 5000;
  grow = [];
  vi.spyOn(globalThis, "scrollY", "get").mockImplementation(() => scrolled);
  vi.stubGlobal("scrollTo", (_x: number, y: number) => {
    scrolled = Math.min(y, tallest);
  });
  vi.stubGlobal("requestAnimationFrame", (draw: () => void) => {
    draw();
    return 0;
  });
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private readonly seen: () => void) {}
      observe(): void {
        grow.push(this.seen);
      }
      disconnect(): void {
        grow = grow.filter((one) => one !== this.seen);
      }
    },
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
  window.localStorage.clear();
});

describe("scrolling to a place the page has not grown to yet", () => {
  it("goes again whenever the page's height changes, also once it is there", () => {
    tallest = 100;
    scrollWhenTall(900);
    expect(scrolled).toBe(100);
    tallest = 2000;
    grow.forEach((seen) => seen());
    expect(scrolled).toBe(900);
    // The answer arrives above what was on the screen, and the page moves with it.
    scrolled = 2800;
    grow.forEach((seen) => seen());
    expect(scrolled).toBe(900);
  });

  it("keeps the browser from moving the page meanwhile, and not after", () => {
    const anchor = () => document.documentElement.style.getPropertyValue("overflow-anchor");
    const stop = scrollWhenTall(900);
    expect(anchor()).toBe("none");
    stop();
    expect(anchor()).toBe("");
    // Ending it twice leaves the next one alone.
    const next = scrollWhenTall(300);
    stop();
    expect(anchor()).toBe("none");
    next();
  });

  it.each(["touchstart", "wheel", "keydown", "pointerdown"])("gives way to a %s", (type) => {
    tallest = 100;
    scrollWhenTall(900);
    expect(grow).toHaveLength(1);
    globalThis.dispatchEvent(new Event(type));
    expect(grow).toHaveLength(0);
  });

  it("gives up after a while", () => {
    vi.useFakeTimers();
    tallest = 100;
    scrollWhenTall(900);
    vi.advanceTimersByTime(SCROLL_WAIT_MS);
    expect(grow).toHaveLength(0);
  });
});

/** A frame whose tab row lies `lies` pixels down the page, and whether it has stuck. */
function frameWith(lies: number, stuck: boolean): HTMLElement {
  const frame = document.createElement("div");
  const row = document.createElement("div");
  row.className = "otl-stick";
  row.toggleAttribute("data-stuck", stuck);
  row.getBoundingClientRect = () => ({ top: lies - scrolled }) as DOMRect;
  frame.append(row);
  return frame;
}

describe("a tapped tab", () => {
  it("starts right under the stuck row", () => {
    scrolled = 1400;
    toTabTop(frameWith(180, true));
    expect(scrolled).toBe(180);
  });

  it("leaves the page alone while the title is still on the screen", () => {
    scrolled = 40;
    expect(toTabTop(frameWith(180, false))).toBeNull();
    expect(scrolled).toBe(40);
    expect(toTabTop(null)).toBeNull();
  });
});

function fakePage() {
  const entries: unknown[] = [null];
  let at = 0;
  const heard = new Map<string, Set<(event: { state: unknown }) => void>>();
  const of = (type: string) => heard.get(type) ?? heard.set(type, new Set()).get(type)!;
  const history = {
    scrollRestoration: "auto" as "auto" | "manual",
    get state() {
      return entries[at];
    },
    pushState(state: unknown) {
      entries.splice(at + 1, entries.length, state);
      at += 1;
    },
    replaceState(state: unknown) {
      entries[at] = state;
    },
  };
  const page = {
    history,
    get scrollY() {
      return scrolled;
    },
    addEventListener: (type: string, f: (event: { state: unknown }) => void) => of(type).add(f),
    removeEventListener: (type: string, f: (event: { state: unknown }) => void) =>
      of(type).delete(f),
  } as unknown as HistoryPage;
  const fire = (type: string) => of(type).forEach((f) => f({ state: entries[at] }));
  const back = () => {
    at -= 1;
    fire("popstate");
  };
  return { page, history, back, fire };
}

describe("the place left, kept in the history", () => {
  it("comes back with Back, to the pixel", () => {
    const fake = fakePage();
    const tabs = browserTabHistory(fake.page);
    const heard = vi.fn();
    tabs.listen(heard);
    tabs.replace("waivers");
    scrolled = 1234;
    tabs.push("lineup");
    scrolled = 0;
    fake.back();
    expect(heard).toHaveBeenCalledWith("waivers", 1234);
  });

  it("keeps a first visit's place without naming a tab", () => {
    const fake = fakePage();
    const tabs = browserTabHistory(fake.page);
    const heard = vi.fn();
    tabs.listen(heard);
    scrolled = 90;
    tabs.push("lineup");
    fake.back();
    expect(heard).toHaveBeenCalledWith(null, 90);
  });

  it("knows the place noted while a tab was read, for one left with Back", () => {
    const fake = fakePage();
    const heard = vi.fn();
    browserTabHistory(fake.page).listen(heard);
    fake.history.pushState({ "ontheclock-league-tab": "waivers", "ontheclock-place": 640 });
    fake.fire("popstate");
    expect(heard).toHaveBeenCalledWith("waivers", 640);
  });

  it("does the scrolling itself only while the page is open", () => {
    const fake = fakePage();
    const stop = browserTabHistory(fake.page).listen(() => undefined);
    expect(fake.history.scrollRestoration).toBe("manual");
    stop();
    expect(fake.history.scrollRestoration).toBe("auto");
  });
});

describe("the tab row's wrapper", () => {
  const draw = (height: number) => {
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(height);
    const style = globalThis.getComputedStyle.bind(globalThis);
    vi.stubGlobal("getComputedStyle", (el: Element) =>
      el.classList.contains("otl-stick") ? { position: "sticky", top: "0px" } : style(el),
    );
    render(<TabBar tabs={[]} view="lineup" onPick={() => undefined} />);
    return document.querySelector<HTMLElement>(".otl-stick")!;
  };
  const scrollTo = (row: HTMLElement, y: number, top: number) => {
    scrolled = y;
    row.getBoundingClientRect = () => ({ top }) as DOMRect;
    globalThis.dispatchEvent(new Event("scroll"));
  };

  it("is marked once it has stuck, and not before", async () => {
    const row = draw(48);
    await vi.waitFor(() => {
      scrollTo(row, 40, 120);
      expect(document.documentElement.style.getPropertyValue("--otl-stick-h")).toBe("48px");
    });
    expect(row.hasAttribute("data-stuck")).toBe(false);
    scrollTo(row, 400, 0);
    expect(row.hasAttribute("data-stuck")).toBe(true);
    expect(row.hasAttribute("data-loose")).toBe(false);
  });

  it("does not stick when it would take over a quarter of the screen", async () => {
    const row = draw(Math.ceil(globalThis.innerHeight / 4) + 1);
    await vi.waitFor(() => expect(row.hasAttribute("data-loose")).toBe(true));
  });
});
