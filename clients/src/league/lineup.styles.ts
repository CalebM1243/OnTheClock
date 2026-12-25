/** The Lineup tab's own styles (after the league page's shared ones). */
export const LINEUP_CSS = `
.otl-lineup, .otl-wv, .otl-lineup-left, .otl-lineup-right { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
.otl-wv-left, .otl-wv-right { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
.otl-wv-head { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-wv-head:empty { display: none; }
@media (min-width: 900px) {
  .otl-lineup[data-wide="true"], .otl-wv { display: grid; column-gap: var(--ot-space-4); grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); align-items: start; }
  .otl-lineup[data-wide="true"] > *, .otl-wv > * { grid-column: 1 / -1; }
  .otl-lineup[data-wide="true"] > .otl-lineup-left, .otl-wv > .otl-wv-left, .otl-wv > .otl-wv-roster { grid-column: 1; }
  .otl-lineup[data-wide="true"] > .otl-lineup-right, .otl-wv > .otl-wv-right { grid-column: 2; }
  .otl-wv { grid-template-rows: auto auto 1fr; }
  .otl-wv > .otl-wv-head { grid-row: 1; }
  .otl-wv > .otl-wv-left { grid-row: 2; }
  .otl-wv > .otl-wv-right { grid-row: 2 / 4; }
  .otl-wv > .otl-wv-roster { grid-row: 3; }
}
.otl-lineup p.ots-card { margin: 0; }
.otl-notes:empty { display: none; }
.otl-lineup-about { grid-column: 1 / -1; }
.otl-locked { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otl-lone { container-type: inline-size; }
.ots-card > p + .otl-swaps, .ots-card > p + .otl-lone { margin-top: var(--ot-space-3); }
.otl-swaps { container-type: inline-size; list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otl-swap { padding: var(--ot-space-3) 0; min-width: 0; }
.otl-swap:first-child { padding-top: 0; }
.otl-swaps:last-child > .otl-swap:last-child, .otl-lone > .otl-swap { padding-bottom: 0; }
.otl-swap + .otl-swap { border-top: 1px solid var(--ot-line); }
.otl-hole .otl-effect + .ot-btn { margin-top: var(--ot-space-2); }
section.otl-danger { border: 2px solid var(--ot-bad); }
.ots-card .otl-warning { margin: 0 0 var(--ot-space-3); color: var(--ot-bad); font-weight: 700; }
.otl-mine td { font-weight: 700; }
.ots-card .otl-line { margin: 0 0 var(--ot-space-1); overflow-wrap: anywhere; }
.ots-card .otl-effect { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.ots-card .otl-face-line { display: flex; align-items: center; }
.otl-face-line .op-lead { flex: none; }
.otl-lineup h2, .otl-wv h2 { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.otl-by-when { color: var(--ot-accent-text); }
.otl-seat-team { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 600; }
.otl-seat { display: flex; align-items: center; }
.otl-seat .otl-slot { flex: none; width: 44px; }
.otl-seat-who { min-width: 0; }
.otl-notes > * { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-sm); color: var(--ot-muted); }
.otl-alertlink { background: none; border: 0; padding: 0 var(--ot-space-1); min-height: 44px; flex: none; color: var(--ot-link); font: inherit; font-size: var(--ot-text-sm); text-decoration: underline; cursor: pointer; }
.otl-slot { display: inline-block; min-width: 3.4em; color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 700; }
.ots-card .otl-steps { margin: var(--ot-space-2) 0; padding-left: 1.4rem; }
.otl-steps li { margin-bottom: var(--ot-space-2); }
.otl-watch { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 44px; margin-bottom: var(--ot-space-3); font-weight: 700; }
.otl-watch input { width: 22px; height: 22px; flex: none; accent-color: var(--ot-accent-mark); }
.ots-card .otl-alert-actions { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); align-items: center; margin: 0; }
`;
