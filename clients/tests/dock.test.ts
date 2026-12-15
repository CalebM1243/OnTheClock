import { describe, expect, it } from "vitest";

import {
  DOCK_GAP,
  ESPN_DOCK,
  MIN_DOCKED_WIDTH,
  MIN_DOCK_VIEWPORT,
  PANEL_WIDTH,
  dockWidth,
  dockedHostCss,
  pageCss,
} from "../src/extension/dock";

describe("dockWidth", () => {
  it.each([
    // Wide windows: the full panel, and the page keeps at least its own minimum.
    [1920, PANEL_WIDTH],
    [1568, PANEL_WIDTH],
    [1440, PANEL_WIDTH],
    // A laptop window: the panel narrows so ESPN's offer button stays clear.
    [1366, 1366 - ESPN_DOCK.minPageWidth - 2 * DOCK_GAP],
    // Narrower still: the panel stops at its minimum and the page scrolls.
    [1280, MIN_DOCKED_WIDTH],
    [MIN_DOCK_VIEWPORT, MIN_DOCKED_WIDTH],
  ])("gives a %i px window a %i px panel", (viewport, width) => {
    expect(dockWidth(viewport, ESPN_DOCK)).toBe(width);
  });

  it("leaves ESPN's room its measured width wherever the panel is full size", () => {
    for (let viewport = MIN_DOCK_VIEWPORT; viewport <= 2560; viewport += 1) {
      const width = dockWidth(viewport, ESPN_DOCK);
      expect(width).not.toBeNull();
      expect(width).toBeGreaterThanOrEqual(MIN_DOCKED_WIDTH);
      expect(width).toBeLessThanOrEqual(PANEL_WIDTH);
      if ((width as number) > MIN_DOCKED_WIDTH)
        expect(viewport - (width as number) - 2 * DOCK_GAP).toBeGreaterThanOrEqual(
          ESPN_DOCK.minPageWidth,
        );
    }
  });

  it.each([MIN_DOCK_VIEWPORT - 1, 800, 0, -5, Number.NaN, Number.POSITIVE_INFINITY])(
    "floats in a %s px window",
    (viewport) => {
      expect(dockWidth(viewport, ESPN_DOCK)).toBeNull();
    },
  );

  it("gives a page with a small minimum the full panel", () => {
    expect(dockWidth(1100, { minPageWidth: 600 })).toBe(PANEL_WIDTH);
  });
});

describe("dock css", () => {
  it("takes the panel and both gaps off the body's right side", () => {
    expect(pageCss(400)).toBe("html > body { margin-right: 424px !important; }");
  });

  it("sizes the host to the docked width, pinned to the right", () => {
    const css = dockedHostCss(333);
    expect(css).toContain("width: 333px;");
    expect(css).toContain("right: 12px;");
    expect(css).toContain("position: fixed;");
    expect(css).not.toContain("max-width");
  });
});
