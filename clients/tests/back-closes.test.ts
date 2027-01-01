import { describe, expect, it } from "vitest";

import { browserTabHistory, closeAllOver, type HistoryPage } from "../src/league/tab-history";

/** A page whose steps back land only when `land` is called, as a browser's do later. */
function page() {
  const listeners: { on: Parameters<HistoryPage["addEventListener"]>[1]; capture: boolean }[] = [];
  const moves: number[] = [];
  let at = 0;
  const made: HistoryPage = {
    history: {
      state: null,
      pushState: () => void (at += 1),
      replaceState: () => undefined,
      back: () => void moves.push(-1),
      go: (delta) => void moves.push(delta),
    },
    addEventListener: (_type, on, capture = false) => void listeners.push({ on, capture }),
    removeEventListener: (_type, on) => {
      const found = listeners.findIndex((l) => l.on === on);
      if (found >= 0) listeners.splice(found, 1);
    },
  };
  const land = (): void => {
    at += moves.shift() ?? -1; // nothing asked for: the person's own Back
    let stopped = false;
    const event = { state: null, stopImmediatePropagation: () => void (stopped = true) };
    for (const l of [...listeners].sort((a, b) => Number(b.capture) - Number(a.capture))) {
      if (stopped) break;
      if (listeners.includes(l)) l.on(event);
    }
  };
  return { made, land, moves, depth: () => at };
}

/** "My team" with the player view over it, as two parts of the page open them. */
function two() {
  const world = page();
  const gone: string[] = [];
  const team = browserTabHistory(world.made).over!(() => gone.push("team"));
  const view = browserTabHistory(world.made).over!(() => gone.push("view"));
  return { ...world, gone, team, view };
}

describe("what stands over the page", () => {
  it("closes only the top one on each Back", () => {
    const { land, gone, moves, depth } = two();
    land();
    expect(gone).toEqual(["view"]);
    land();
    expect(gone).toEqual(["view", "team"]);
    expect([moves, depth()]).toEqual([[], 0]);
  });

  it("leaves no step when both close by themselves at once", () => {
    for (const order of ["team first", "view first"]) {
      const { land, gone, team, view, moves, depth } = two();
      if (order === "team first") team.drop();
      view.back();
      if (order === "view first") team.drop();
      land();
      expect(moves).toEqual([-1]);
      land();
      expect([gone, moves, depth()]).toEqual([["view"], [], 0]);
    }
  });

  it("takes its step away when it closes by itself", () => {
    const { made, land, moves, depth } = page();
    const step = browserTabHistory(made).over!(() => {
      throw new Error("already closed");
    });
    step.drop();
    step.drop();
    expect(moves).toEqual([-1]);
    land();
    expect(depth()).toBe(0);
  });

  it("goes past all of them before the page leaves, unheard by the page", () => {
    const world = two();
    const heard: string[] = [];
    world.made.addEventListener("popstate", () => heard.push("page"));
    closeAllOver(world.made, () => heard.push("then"));
    expect(world.moves).toEqual([-2]);
    world.land();
    expect([heard, world.gone, world.depth()]).toEqual([["then"], [], 0]);
    closeAllOver(world.made, () => heard.push("at once"));
    expect(heard).toEqual(["then", "at once"]);
  });
});

describe("the extension", () => {
  it("never touches the draft room's history", () => {
    const files = import.meta.glob<string>("../src/{extension,ui}/**/*.{ts,tsx}", {
      query: "?raw",
      import: "default",
      eager: true,
    });
    for (const [name, text] of Object.entries(files)) {
      expect(text, name).not.toMatch(/pushState\(|browserTabHistory/);
    }
  });
});
