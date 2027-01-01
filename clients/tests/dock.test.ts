import { describe, expect, it } from "vitest";

import {
  DOCK_GAP,
  ESPN_DOCK,
  MIN_DOCKED_WIDTH,
  MIN_DOCK_VIEWPORT,
  PANEL_WIDTH,
  TIGHT_GAP,
  TIGHT_WIDTH,
  dockPlace,
  dockedHostCss,
  pageCss,
} from "../src/extension/dock";

describe("dockPlace", () => {
  it.each([
    // Wide windows: the full panel, and the page keeps at least its own minimum.
    [1920, PANEL_WIDTH],
    [1568, PANEL_WIDTH],
    [1440, PANEL_WIDTH],
    // A laptop window: the panel narrows so ESPN's offer button stays clear.
    [1366, 1366 - ESPN_DOCK.minPageWidth - 2 * DOCK_GAP],
    [ESPN_DOCK.minPageWidth + 2 * DOCK_GAP + MIN_DOCKED_WIDTH, MIN_DOCKED_WIDTH],
  ])("gives a %i px window a %i px panel with the usual gap", (viewport, width) => {
    expect(dockPlace(viewport, ESPN_DOCK)).toEqual({ width, gap: DOCK_GAP });
  });

  it.each([
    // Narrower still: small gaps, and the panel ends where the offer button does.
    [1359, MIN_DOCKED_WIDTH],
    [1280, 1280 - ESPN_DOCK.buttonsEnd - 2 * TIGHT_GAP],
    // It stops where its tables would break.
    [MIN_DOCK_VIEWPORT, TIGHT_WIDTH],
  ])("gives a %i px window a %i px panel with a small gap", (viewport, width) => {
    expect(dockPlace(viewport, ESPN_DOCK)).toEqual({ width, gap: TIGHT_GAP });
  });

  it("never lies over ESPN's offer button from a 1,280 px window up", () => {
    for (let viewport = 1280; viewport <= 2560; viewport += 1) {
      const place = dockPlace(viewport, ESPN_DOCK);
      if (place === null) throw new Error(`floats at ${viewport}`);
      expect(place.width).toBeGreaterThanOrEqual(TIGHT_WIDTH);
      expect(place.width).toBeLessThanOrEqual(PANEL_WIDTH);
      expect(viewport - place.gap - place.width).toBeGreaterThanOrEqual(ESPN_DOCK.buttonsEnd);
    }
  });

  it.each([MIN_DOCK_VIEWPORT - 1, 800, 0, -5, Number.NaN, Number.POSITIVE_INFINITY])(
    "floats in a %s px window",
    (viewport) => {
      expect(dockPlace(viewport, ESPN_DOCK)).toBeNull();
    },
  );

  it("gives a page with a small minimum the full panel", () => {
    expect(dockPlace(1100, { minPageWidth: 600, buttonsEnd: 580 })?.width).toBe(PANEL_WIDTH);
  });
});

describe("dock css", () => {
  it("takes the panel and both gaps off the body's right side", () => {
    expect(pageCss({ width: 400, gap: 12 })).toBe(
      "html > body { margin-right: 424px !important; }",
    );
  });

  it("sizes the host to the docked width, pinned to the right", () => {
    const css = dockedHostCss({ width: 333, gap: 12 });
    expect(css).toContain("width: 333px;");
    expect(css).toContain("right: 12px;");
    expect(css).toContain("position: fixed;");
    expect(css).not.toContain("max-width");
  });
});
