/** Making room on the page for the open panel.
 *
 * On ESPN the panel, floating over the right edge, covers the draft room's own
 * controls: in a salary cap room the offer button and the manual offer box sit
 * under it, and in every room the "Picks" column. Docked, the page's <body> gives
 * up a strip on the right for the panel and ESPN lays its room out in the rest
 * (measured in a live mock: the room reflows to the narrower body, header included).
 *
 * ESPN's room does not shrink past about 1,004 px, so in a narrow window the panel gets
 * narrower first, down to MIN_DOCKED_WIDTH. Narrower still (a 1,280 px laptop), it gives
 * up the gaps around it and a little more, so that the offer button stays in the clear. */

/** How a page is docked: the narrowest the page's own layout can go, and where the last of
 * its buttons ends then (the panel never lies over that while it fits beside it). */
export interface DockSpec {
  readonly minPageWidth: number;
  readonly buttonsEnd: number;
}

/** ESPN's draft room, measured 12-15 in a live salary cap mock: the main column
 * ends at 1,004 px whatever the body's width, and the offer button at 989 px. */
export const ESPN_DOCK: DockSpec = { minPageWidth: 1_016, buttonsEnd: 989 };

/** Yahoo's draft room has not been measured in a real room (issue #1133), so its panel
 * floats (no spec) until a width is measured: then this becomes a `DockSpec`. */
export const YAHOO_DOCK: DockSpec | null = null;

export const PANEL_WIDTH = 400;
export const MIN_DOCKED_WIDTH = 320;
/** Space between the panel and the window's edges, and between page and panel. */
export const DOCK_GAP = 12;
/** Below this window width the panel floats, as on Sleeper: a docked panel would
 * leave the page too little room to be used at all. */
export const MIN_DOCK_VIEWPORT = 1_024;
export const DOCK_STYLE_ID = "ontheclock-dock";

/** The docked panel: its width, and the space around it. */
export interface DockPlace {
  readonly width: number;
  readonly gap: number;
}

/** The gap in a window too narrow for the usual one, and the narrowest panel there (its
 * tables still show whole names at 280 px). */
export const TIGHT_GAP = 4;
export const TIGHT_WIDTH = 280;

/** Where the docked panel goes in a window `viewport` px wide, or null when it should float
 * instead. */
export function dockPlace(viewport: number, spec: DockSpec): DockPlace | null {
  if (!Number.isFinite(viewport) || viewport < MIN_DOCK_VIEWPORT) return null;
  const room = Math.floor(viewport - spec.minPageWidth - 2 * DOCK_GAP);
  if (room >= MIN_DOCKED_WIDTH) return { width: Math.min(PANEL_WIDTH, room), gap: DOCK_GAP };
  const beside = Math.floor(viewport - spec.buttonsEnd - 2 * TIGHT_GAP);
  return { width: Math.min(MIN_DOCKED_WIDTH, Math.max(TIGHT_WIDTH, beside)), gap: TIGHT_GAP };
}

/** The page's share of the window: everything left of the panel and its gaps. */
export function pageCss({ width, gap }: DockPlace): string {
  return `html > body { margin-right: ${width + 2 * gap}px !important; }`;
}

/** The panel's host when docked: the same card as the floating one. */
export function dockedHostCss({ width, gap }: DockPlace): string {
  return (
    `all: initial; color-scheme: light dark; box-sizing: border-box; position: fixed; top: ${gap}px; right: ${gap}px; ` +
    `bottom: ${gap}px; width: ${width}px; z-index: 2147483000; border-radius: ${gap === DOCK_GAP ? 16 : 12}px; ` +
    "overflow: hidden; border: 1px solid light-dark(#e8dac5, #443229); box-shadow: 0 24px 60px rgba(0,0,0,0.55); " +
    "display: block;"
  );
}
