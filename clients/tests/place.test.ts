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

it("notes the place as the page is left, beside what the page keeps there", () => {
  history.replaceState({ tab: "waivers" }, "");
  keepPlace(0);
  at(900);
  dispatchEvent(new Event("pagehide"));
  expect(history.state).toMatchObject({ tab: "waivers" });
  expect(place()).toBe(900);
  expect(history.scrollRestoration).toBe("manual");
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

it("knows the place after a reload, when what history was told as the page went is lost", () => {
  keepPlace(0);
  history.replaceState({ tab: "lineup", "ontheclock-place": 400 }, ""); // from an earlier Back
  const was: unknown = history.state;
  at(900);
  dispatchEvent(new Event("pagehide"));
  history.replaceState(was, "");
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
