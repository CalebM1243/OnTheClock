/** The Lineup tab's own styles (after the league page's shared ones). */
export const LINEUP_CSS = `
.otl-lineup { display: flex; flex-direction: column; gap: var(--ot-space-4); }
.otl-lineup > p.ots-card { margin: 0; }
.ots-card .otl-odds { margin: 0; font-size: var(--ot-text-md); }
.otl-odds-number { display: block; font-size: 44px; line-height: 1.1; font-weight: 800; font-variant-numeric: tabular-nums; color: var(--ot-accent); }
.ots-card .otl-odds-after { margin: var(--ot-space-2) 0 0; color: var(--ot-good); }
.ots-card .otl-score { margin: 0 0 var(--ot-space-1); font-size: var(--ot-text-md); font-variant-numeric: tabular-nums; }
.otl-locked { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otl-swaps { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-swap { padding: var(--ot-space-3); border-radius: var(--ot-radius-md); background: var(--ot-inset); border: 1px solid var(--ot-line); min-width: 0; }
.otl-hole { border-color: var(--ot-bad); }
.ots-card.otl-danger { border: 2px solid var(--ot-bad); }
.ots-card .otl-warning { margin: 0 0 var(--ot-space-3); color: var(--ot-bad); font-weight: 700; }
.otl-mine td { font-weight: 700; }
.ots-card .otl-line { margin: 0 0 var(--ot-space-1); overflow-wrap: anywhere; }
/* The verb keeps its own column, so a long name wraps beside it, not under it. */
.ots-card .otl-swapline { display: grid; grid-template-columns: 3.6rem minmax(0, 1fr); align-items: baseline; }
.otl-verb { color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 700; text-transform: uppercase; }
.otl-proj { font-variant-numeric: tabular-nums; color: var(--ot-text-2); }
.otl-range { display: block; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-card .otl-effect { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otl-slot { display: inline-block; min-width: 3.4em; color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 700; }
.ots-card .otl-steps { margin: var(--ot-space-2) 0; padding-left: 1.4rem; }
.otl-steps li { margin-bottom: var(--ot-space-2); }
.otl-watch { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 44px; margin-bottom: var(--ot-space-3); font-weight: 700; }
.otl-watch input { width: 22px; height: 22px; flex: none; accent-color: var(--ot-accent); }
.ots-card .otl-alert-actions { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); align-items: center; margin: 0; }
`;
