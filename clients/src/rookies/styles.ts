/** The rookies page's own styles, over the frame and cards. */
export const ROOKIES_CSS = `
.otr-seg { margin: 0 var(--ot-space-3) var(--ot-space-3) 0; flex-wrap: wrap; }
.otr-seg button { flex: 0 1 auto; min-width: 44px; padding-inline: var(--ot-space-3); }
@media (max-width: 899px) { .otr-order { flex-wrap: nowrap; align-self: stretch; width: 100%; } .otr-order button { flex: 1 1 auto; min-width: 0; padding-inline: var(--ot-space-1); } }
.otr-list { list-style: none; margin: 0 0 var(--ot-space-3); padding-block: 0; }
.otr-top { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2) var(--ot-space-3); margin-bottom: var(--ot-space-2); }
.otr-top h2 { margin: 0 var(--ot-space-2) 0 0; flex-basis: 100%; }
.otr-top .otr-seg { margin: 0; }
.otr-card .otr-main > p, .otr-card .otr-figures { line-height: 1.35; }
.otr-card { display: flex; align-items: flex-start; gap: var(--ot-space-2); position: relative; padding: var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); }
.otr-card:last-child { border-bottom: 0; }
.otr-main { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.otr-main p { margin: 0; }
.otr-where { font-size: var(--ot-text-sm); }
.otr-figures { display: flex; flex-wrap: wrap; gap: 0 var(--ot-space-2); margin: 0; font-variant-numeric: tabular-nums; }
.otr-figures div { display: flex; align-items: baseline; gap: var(--ot-space-1); }
.otr-figures dt { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otr-figures dd { margin: 0; font-weight: 700; }
.otr-name small, .otr-note { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-frame .otr-card button.otc-star { position: absolute; top: 0; right: 0; }
.otr-card .otr-name { padding-right: 40px; }
.otr-moved { font-size: var(--ot-text-xs); font-weight: 700; white-space: nowrap; color: var(--ot-muted); }
.otr-moved[data-way="up"] { color: var(--ot-good); }
.otr-row .otc-star { z-index: 1; min-width: 44px; min-height: 44px; color: var(--ot-muted); }
.otr-row .otc-star[aria-pressed="true"] { color: var(--ot-accent-mark); }
.otr-table { display: table; width: 100%; margin: 0; border-collapse: collapse; font-variant-numeric: tabular-nums; }
.otr-table th, .otr-table td { padding: 0 var(--ot-space-2); border-bottom: 1px solid var(--ot-line); text-align: right; vertical-align: middle; }
.otr-table tbody tr:last-child > * { border-bottom: 0; }
.otr-table tbody tr { cursor: pointer; }
.otr-table tbody tr:hover { background: var(--ot-raised); }
.otr-table th:first-child { text-align: left; font-weight: 400; }
.otr-table thead th { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 600; vertical-align: bottom; }
.otr-table thead th { padding-block: 0; }
.otr-table thead button { min-height: 44px; min-width: 44px; padding: 0; border: 0; background: none; color: inherit; font: inherit; text-align: right; cursor: pointer; }
.otr-table thead [aria-sort] { color: var(--ot-text); }
.otr-table .otr-split th { padding-top: var(--ot-space-4); font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.otr-table tbody .otr-split { cursor: auto; background: none; }
.otr-who { position: relative; display: flex; align-items: center; gap: var(--ot-space-2); }
.otr-draft { white-space: nowrap; }
.otr-board { display: inline-flex; align-items: center; min-height: 44px; }
@media (min-width: 900px) { .otr-top h2 { flex-basis: auto; } .otr-list { padding-block: 0; } }
/* Where the Player column has the room, the title and positions stand in the table's head
   row, so ten rookies fit on the first screen. */
@media (min-width: 1200px) {
  .otr-top:has(+ .otr-list) { position: relative; z-index: 1; width: fit-content; height: 46px; margin-bottom: -46px; padding-left: var(--ot-space-4); flex-wrap: nowrap; }
  .otr-table thead th:first-child { color: transparent; width: 26rem; }
  .otr-table thead th { height: 46px; }
}
.otr-later { font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
`;
