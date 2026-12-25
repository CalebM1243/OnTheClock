/** The Playoff odds tab's styles (added after the shared ones). */
export const ODDS_CSS = `
.otl-grid { stroke: var(--ot-grid); stroke-width: 1; }
.otl-axis { fill: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otl-line path { stroke-linejoin: round; stroke-linecap: round; }
.otl-other path { stroke: var(--ot-other); stroke-width: 1.5; }
.otl-other .otl-end { fill: var(--ot-faint); font-size: var(--ot-text-xs); }
.otl-lead path { stroke: var(--ot-other); stroke-width: 1.5; }
.otl-lead .otl-end { fill: var(--ot-faint); font-size: var(--ot-text-xs); }
/* A phone names a few lines only: the best and the last stand out, the rest step back. */
.otl-few .otl-lead path { stroke: var(--ot-text-2); stroke-width: 2.25; }
.otl-few .otl-lead .otl-end { fill: var(--ot-text-2); font-weight: 650; }
.otl-few .otl-other path { opacity: .45; }
.otl-mine path { stroke: var(--ot-series-1); stroke-width: 3.5; }
.otl-mine circle:not(.otl-swing) { fill: var(--ot-series-1); }
.otl-mine .otl-end { fill: var(--ot-accent-mark); font-size: var(--ot-text-xs); font-weight: 700; }
.otl-picked path { stroke: var(--ot-series-2); stroke-width: 3; stroke-dasharray: 8 4; }
.otl-picked rect { fill: var(--ot-series-2); }
.otl-picked .otl-end { fill: var(--ot-link); font-size: var(--ot-text-xs); font-weight: 700; }
@media (forced-colors: active) { .otl-line .otl-end { fill: CanvasText; } }
.otl-swing { fill: none; stroke: var(--ot-text); stroke-width: 2; }
.otl-legend { display: flex; flex-direction: column; }
.ots-frame .otl-legend button { display: flex; align-items: center; gap: var(--ot-space-3); width: calc(100% + 2 * var(--ot-space-2)); min-height: 48px; padding: var(--ot-space-2); margin: 0 calc(-1 * var(--ot-space-2)); box-sizing: border-box; border: 0; border-radius: var(--ot-radius-md); background: transparent; color: var(--ot-text); font: inherit; text-align: left; white-space: normal; cursor: pointer; }
.ots-frame .otl-legend button:hover { background: var(--ot-raised); }
.ots-frame .otl-legend button[aria-pressed="true"] { background: var(--ot-raised); box-shadow: inset 3px 0 0 var(--ot-series-2); }
.otl-legend button[aria-pressed="true"] .otl-meter > span { background: var(--ot-series-2); }
.otl-legend .otl-fig-num { min-width: 44px; text-align: right; }
.ots-card .otl-group + .otl-swings { margin-top: var(--ot-space-2); }
.otl-swings { list-style: none; margin: 0 0 var(--ot-space-2); padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); color: var(--ot-text-2); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otl-swings li { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 32px; }
.otl-details summary { min-height: var(--ot-control); display: flex; align-items: center; cursor: pointer; color: var(--ot-link); }
.otl-scroll { position: relative; overflow-x: auto; }
.otl-odds-table th, .otl-odds-table td { white-space: nowrap; }
.otl-odds-table td.num { text-align: right; }
.otl-now { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3) var(--ot-space-4); }
.otl-now-num { font-family: var(--ot-font-head); font-size: var(--ot-text-display); line-height: 1; font-weight: 700; color: var(--ot-text); flex: none; white-space: nowrap; }
.otl-now-text { flex: 1 1 14rem; min-width: 0; color: var(--ot-text-2); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otl-now-about { color: var(--ot-text); font-size: var(--ot-text-base); font-weight: 600; }
.otl-now-bar { flex: 1 0 100%; }
.otl-now-none { margin: 0; color: var(--ot-text-2); }
.ots-frame .otl-odds-table th[scope="row"] { position: sticky; left: 0; min-width: 84px; max-width: 132px; background: var(--ot-surface); text-align: left; white-space: normal; overflow-wrap: break-word; }
.otl-odds-table thead th:first-child { box-sizing: border-box; position: sticky; left: 0; background: var(--ot-surface); }
.otl-bk { margin-top: var(--ot-space-4); }
.otl-bk-list + .otl-bk-out { margin-top: var(--ot-space-3); padding-top: var(--ot-space-3); border-top: 1px solid var(--ot-line); font-size: var(--ot-text-sm); }
.otl-bk-out { margin: 0 0 var(--ot-space-2); padding: 0; list-style: none; }
.otl-bk-out { color: var(--ot-text-2); overflow-wrap: anywhere; }
.otl-bk-out li { margin-bottom: 2px; }
`;
