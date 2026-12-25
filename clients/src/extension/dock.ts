/** Making room on the page for the open panel.
 *
 * On ESPN the panel, floating over the right edge, covers the draft room's own
 * controls: in a salary cap room the offer button and the manual offer box sit
 * under it, and in every room the "Picks" column. Docked, the page's <body> gives
 * up a strip on the right for the panel and ESPN lays its room out in the rest
 * (measured in a live mock: the room reflows to the narrower body, header included).
 *
 * ESPN's room does not shrink past about 1,004 px, so in a narrow window the
 * panel gets narrower first, down to MIN_DOCKED_WIDTH, before it eats into that. */

/** How a page is docked: the narrowest the page's own layout can go. */
export interface DockSpec {
  readonly minPageWidth: number;
}

/** ESPN's draft room, measured 12-15 in a live salary cap mock: the main column
 * ends at 1,004 px whatever the body's width, and the offer button at 989 px. */
export const ESPN_DOCK: DockSpec = { minPageWidth: 1_016 };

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

/** The docked panel's width in a window `viewport` px wide, or null when the panel
 * should float instead. */
export function dockWidth(viewport: number, spec: DockSpec): number | null {
  if (!Number.isFinite(viewport) || viewport < MIN_DOCK_VIEWPORT) return null;
  const room = viewport - spec.minPageWidth - 2 * DOCK_GAP;
  return Math.min(PANEL_WIDTH, Math.max(MIN_DOCKED_WIDTH, Math.floor(room)));
}

/** The page's share of the window: everything left of the panel and its gaps. */
export function pageCss(width: number): string {
  return `html > body { margin-right: ${width + 2 * DOCK_GAP}px !important; }`;
}

/** The panel's host when docked: the same card as the floating one, `width` wide. */
export function dockedHostCss(width: number): string {
  return (
    `all: initial; color-scheme: light dark; position: fixed; top: ${DOCK_GAP}px; right: ${DOCK_GAP}px; ` +
    `bottom: ${DOCK_GAP}px; width: ${width}px; z-index: 2147483000; border-radius: 16px; ` +
    "overflow: hidden; border: 1px solid light-dark(#dcd4c6, #443229); box-shadow: 0 24px 60px rgba(0,0,0,0.55); " +
    "display: block;"
  );
}
