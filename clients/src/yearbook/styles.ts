/** The yearbook: a list of parts beside the book where there is room, and on paper a white
 * sheet for each part that asks for one, with no row cut in half. */
import { LIGHT_VARS } from "../site/tokens";
import { WIDE_FROM } from "../site/wide";

export const YEARBOOK_CSS = `
.oty { display: grid; gap: var(--ot-space-5); min-width: 0; }
.oty-list ol { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: var(--ot-space-1) var(--ot-space-4); }
.oty-list a { display: inline-flex; align-items: center; min-height: var(--ot-control); }
.oty-book { display: grid; gap: var(--ot-space-5); min-width: 0; }
.oty-part { min-width: 0; scroll-margin-top: var(--ot-space-5); }
.oty-do { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); }
.oty-cover { text-align: center; }
.oty-cover h2 { font-size: var(--ot-text-big); }
.oty-team { display: inline-flex; align-items: center; gap: var(--ot-space-2); min-width: 0; }
.oty-scroll { overflow-x: auto; }
.oty-table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; font-size: var(--ot-text-sm); }
.oty-table th, .oty-table td { text-align: left; padding: var(--ot-space-2) var(--ot-space-2) var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); white-space: nowrap; }
.oty-table tbody th { font-weight: 600; }
.oty-spark { width: 120px; height: 28px; vertical-align: middle; }
.oty-spark polyline { fill: none; stroke: var(--ot-text); stroke-width: 2; }
.oty-teams { display: grid; gap: var(--ot-space-5); grid-template-columns: repeat(auto-fit, minmax(min(100%, 20rem), 1fr)); }
.oty-facts { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: var(--ot-space-1) var(--ot-space-3); margin: var(--ot-space-3) 0; }
.oty-facts dt { color: var(--ot-muted); }
.oty-facts dd { margin: 0; }
.oty-part .otrb-box { max-height: none; }
@media ${WIDE_FROM} {
  .oty { grid-template-columns: 12rem minmax(0, 1fr); align-items: start; }
  .oty-list { position: sticky; top: var(--ot-space-5); }
  .oty-list ol { display: grid; }
}
@media print {
  :root:root:root { color-scheme: light; ${LIGHT_VARS} --ot-bg: #fff; --ot-surface: #fff; }
  body { background: #fff; }
  .oty-frame * { print-color-adjust: exact; -webkit-print-color-adjust: exact; }
  .oty-frame header, .oty-list, .oty-do { display: none !important; }
  .oty { display: block; }
  .oty-book { display: block; }
  .oty-part { margin-bottom: var(--ot-space-5); box-shadow: none; }
  .oty-sheet { break-before: page; }
  .oty-part h2, .oty-part h3 { break-after: avoid; }
  .oty-part tr, .oty-part li, .oty-team-card { break-inside: avoid; }
  .oty-scroll, .oty-part .otrb-box { overflow: visible; }
  .oty-part .otrb .otrb-grid { min-width: 0; --cell: 0px; }
  .oty-table th, .oty-table td { padding: 2px 3px 2px 0; white-space: normal; }
  .oty-scores { font-size: var(--ot-text-xs); }
}
`;
