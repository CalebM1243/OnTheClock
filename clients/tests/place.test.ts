import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { keepPlace, placeBefore } from "../src/site/place";

const place = (): unknown => (history.state as Record<string, unknown>)["ontheclock-place"];
const at = (y: number): void =>
  void Object.defineProperty(window, "scrollY", { value: y, configurable: true, writable: true });
const show = (persisted: boolean): void => {
  dispatchEvent(Object.assign(new Event("pageshow"), { persisted }));
};

let heard: [string, EventListenerOrEventListenerObject][] = [];

beforeEach(() => {
  const add = window.addEventListener.bind(window);
  vi.spyOn(window, "addEventListener").mockImplementation(
    (type: string, on: EventListenerOrEventListenerObject) => {
      heard.push([type, on]);
      add(type, on);
    },
  );
  vi.stubGlobal("requestAnimationFrame", (f: () => void) => f());
  vi.stubGlobal(
    "scrollTo",
    vi.fn((_x: number, y: number) => at(y)),
  );
  history.scrollRestoration = "auto";
  history.replaceState(null, "");
  at(0);
});
afterEach(() => {
  for (const [type, on] of heard) removeEventListener(type, on);
  heard = [];
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("notes the place once a scroll has ended, beside what the page keeps there", () => {
  vi.useFakeTimers();
  history.replaceState({ tab: "waivers" }, "");
  keepPlace(0);
  at(400);
  dispatchEvent(new Event("scroll"));
  vi.advanceTimersByTime(100);
  at(900);
  dispatchEvent(new Event("scroll"));
  vi.advanceTimersByTime(100);
  expect(place()).toBeUndefined();
  vi.advanceTimersByTime(100);
  expect(history.state).toEqual({ tab: "waivers", "ontheclock-place": 900 });
  vi.useRealTimers();
});

it("notes it at a tap too: the link may be tapped before the page stands still", () => {
  keepPlace(0);
  at(900);
  dispatchEvent(new Event("click"));
  expect(place()).toBe(900);
});

it("writes nothing on the entry as the page is left: in Safari it is the one gone back to", () => {
  vi.useFakeTimers();
  keepPlace(0);
  at(900);
  dispatchEvent(new Event("scroll"));
  history.replaceState({ tab: "waivers", "ontheclock-place": 30 }, ""); // Back was pressed
  dispatchEvent(new Event("pagehide"));
  vi.advanceTimersByTime(1000);
  expect(history.state).toEqual({ tab: "waivers", "ontheclock-place": 30 });
  expect(history.scrollRestoration).toBe("manual");
  vi.useRealTimers();
});

it("leaves the entry landed on by Back alone while the old scroll ends", () => {
  vi.useFakeTimers();
  keepPlace(0);
  at(900);
  dispatchEvent(new Event("scroll"));
  history.replaceState({ tab: "lineup" }, "");
  dispatchEvent(new PopStateEvent("popstate"));
  vi.advanceTimersByTime(1000);
  expect(history.state).toEqual({ tab: "lineup" });
  vi.useRealTimers();
});

it("goes back to it, and leaves a first visit alone", () => {
  keepPlace(0);
  expect(scrollTo).not.toHaveBeenCalled();
  keepPlace(900);
  expect(scrollTo).toHaveBeenCalledWith(0, 900);
});

it("gives the scrolling back when the phone had kept the whole page", () => {
  keepPlace(0);
  dispatchEvent(new Event("pagehide"));
  show(false);
  expect(history.scrollRestoration).toBe("manual");
  history.scrollRestoration = "auto";
  dispatchEvent(new Event("pagehide"));
  show(true);
  expect(history.scrollRestoration).toBe("auto");
});

const openedBy = (type: string): void =>
  void vi.spyOn(performance, "getEntriesByType").mockReturnValue([{ type }] as never);

it("knows the place after a reload, from this tab's own storage", () => {
  keepPlace(0);
  history.replaceState({ tab: "lineup", "ontheclock-place": 400 }, ""); // from an earlier Back
  at(900);
  dispatchEvent(new Event("scroll"));
  dispatchEvent(new Event("pagehide"));
  openedBy("reload");
  expect(placeBefore()).toBe(900);
  // Any other way in: the entry's own note, not the last page's.
  openedBy("back_forward");
  expect(placeBefore()).toBe(400);
  history.replaceState(null, "");
  openedBy("navigate");
  expect(placeBefore()).toBe(0);
});

it("leaves alone the place another page kept", () => {
  keepPlace(0);
  at(900);
  dispatchEvent(new Event("scroll"));
  dispatchEvent(new Event("pagehide"));
  history.replaceState(null, "", "/strategies/");
  openedBy("reload");
  expect(placeBefore()).toBe(0);
  history.replaceState(null, "", "/");
});

it("a page reloaded at its top stays there, whatever was noted before", () => {
  keepPlace(0);
  dispatchEvent(new Event("pagehide"));
  history.replaceState({ "ontheclock-place": 400 }, "");
  openedBy("reload");
  expect(placeBefore()).toBe(0);
});

/** `scrollY` as a browser has it: each read is counted, since a read while the page is being
 * left makes the browser lay the whole page out again before the next one may start. */
function counted(y: number): { reads: () => number; move: (to: number) => void } {
  let now = y;
  let reads = 0;
  Object.defineProperty(window, "scrollY", {
    configurable: true,
    get: () => {
      reads += 1;
      return now;
    },
  });
  return { reads: () => reads, move: (to) => void (now = to) };
}

const reloadedPlace = (): number => {
  openedBy("reload");
  return placeBefore();
};

it("never asks the browser where the page stands as the page is left", () => {
  const page = counted(0);
  keepPlace(0);
  page.move(700);
  dispatchEvent(new Event("scroll"));
  const before = page.reads();
  dispatchEvent(new Event("pagehide"));
  expect(page.reads()).toBe(before);
  expect(reloadedPlace()).toBe(700);
});

it("keeps for a reload where the last scroll left the page, not where it began", () => {
  const page = counted(0);
  keepPlace(0);
  for (const y of [120, 480, 2600, 310]) {
    page.move(y);
    dispatchEvent(new Event("scroll"));
  }
  dispatchEvent(new Event("pagehide"));
  expect(reloadedPlace()).toBe(310);
});

it("knows the place of a page that was put in already scrolled", () => {
  counted(540);
  keepPlace(0);
  dispatchEvent(new Event("pagehide"));
  expect(reloadedPlace()).toBe(540);
});

it("keeps the place it went back to, once the page was tall enough", () => {
  counted(0);
  vi.stubGlobal(
    "scrollTo",
    vi.fn((_x: number, y: number) => {
      counted(y);
      dispatchEvent(new Event("scroll"));
    }),
  );
  keepPlace(900);
  dispatchEvent(new Event("pagehide"));
  expect(reloadedPlace()).toBe(900);
});

it("starts each page at its own place: nothing is carried over from the page before", () => {
  const page = counted(0);
  keepPlace(0);
  page.move(800);
  dispatchEvent(new Event("scroll"));
  counted(0);
  keepPlace(0);
  dispatchEvent(new Event("pagehide"));
  expect(reloadedPlace()).toBe(0);
});
