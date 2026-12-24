/** The Playoff odds tab's styles (added after the shared ones). */
export const ODDS_CSS = `
.otl-chart { width: 100%; min-width: 600px; height: auto; margin: var(--ot-space-3) 0 var(--ot-space-1); background: var(--ot-inset); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); }
.otl-grid { stroke: var(--ot-grid); stroke-width: 1; }
.otl-axis { fill: var(--ot-muted); font-size: var(--ot-text-xs); }
.otl-line path { stroke-linejoin: round; stroke-linecap: round; }
.otl-other path { stroke: var(--ot-other); stroke-width: 1.5; }
.otl-other .otl-end { fill: var(--ot-faint); font-size: var(--ot-text-xs); }
.otl-mine path { stroke: var(--ot-series-1); stroke-width: 3.5; }
.otl-mine circle:not(.otl-swing) { fill: var(--ot-series-1); }
.otl-mine .otl-end { fill: var(--ot-accent-mark); font-size: var(--ot-text-xs); font-weight: 700; }
.otl-picked path { stroke: var(--ot-series-2); stroke-width: 3; stroke-dasharray: 8 4; }
.otl-picked rect { fill: var(--ot-series-2); }
.otl-picked .otl-end { fill: var(--ot-link); font-size: var(--ot-text-xs); font-weight: 700; }
.otl-swing { fill: none; stroke: var(--ot-text); stroke-width: 2; }
.otl-legend { display: flex; flex-wrap: wrap; gap: 6px; margin: var(--ot-space-2) 0 var(--ot-space-3); }
.otl-legend button { min-height: 40px; max-width: 100%; padding: 4px var(--ot-space-3); overflow-wrap: anywhere; text-align: left; border-radius: var(--ot-radius-pill); border: 1px solid var(--ot-line-strong); background: var(--ot-inset); color: var(--ot-text-2); font-size: var(--ot-text-sm); cursor: pointer; }
.otl-legend button:hover { border-color: var(--ot-muted); }
.otl-legend button[aria-pressed="true"] { border-color: var(--ot-link); background: var(--ot-raised); color: var(--ot-link); font-weight: 700; }
.otl-sub { margin: var(--ot-space-1) 0 var(--ot-space-2); font-size: var(--ot-text-base); }
.otl-swings { margin: 0 0 var(--ot-space-3); padding-left: 20px; color: var(--ot-text-2); overflow-wrap: anywhere; }
.otl-details summary { min-height: var(--ot-control); display: flex; align-items: center; cursor: pointer; color: var(--ot-link); }
.otl-scroll { overflow-x: auto; }
.otl-odds-table th, .otl-odds-table td { white-space: nowrap; }
.otl-odds-table td.num { text-align: right; }
.otl-now { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); margin: var(--ot-space-2) 0 var(--ot-space-3); padding: var(--ot-space-3); background: var(--ot-inset); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); }
.otl-now-num { font-size: var(--ot-text-display); line-height: 1.1; font-weight: 700; color: var(--ot-text); flex: none; white-space: nowrap; }
.otl-now-text { flex: 1 1 11rem; min-width: 0; color: var(--ot-text-2); overflow-wrap: anywhere; }
.otl-now-about { color: var(--ot-text); font-weight: 600; }
.otl-before { margin: var(--ot-space-4) 0 var(--ot-space-2); font-size: var(--ot-text-md); }
.otl-now-none { margin: var(--ot-space-2) 0 var(--ot-space-3); color: var(--ot-text-2); }
.otl-odds-table th[scope="row"] { position: sticky; left: 0; background: var(--ot-inset); text-align: left; }
.otl-odds-table thead th:first-child { position: sticky; left: 0; background: var(--ot-inset); }
.otl-bk { margin: 0 0 var(--ot-space-3); }
.otl-bk-list, .otl-bk-out { margin: 0 0 var(--ot-space-2); padding: 0; list-style: none; }
.otl-bk-row { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px var(--ot-space-3); padding: var(--ot-space-2) var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: var(--ot-inset); margin-bottom: 6px; }
.otl-bk-mine { border-color: var(--ot-link); font-weight: 700; }
.otl-bk-team { flex: 1 1 10em; min-width: 0; overflow-wrap: anywhere; }
.otl-bk-chance { font-variant-numeric: tabular-nums; }
.otl-bk-vs { color: var(--ot-text-2); font-weight: 400; overflow-wrap: anywhere; }
.otl-bk-out { color: var(--ot-text-2); overflow-wrap: anywhere; }
.otl-bk-out li { margin-bottom: 2px; }
.otl-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
`;
