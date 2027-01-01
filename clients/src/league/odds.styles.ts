import { WIDE_FROM } from "../site/wide";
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
.otl-picks-say { margin: 0; font-weight: 650; }
.otl-picks-weeks { flex-wrap: wrap; }
.otl-picks-games, .otl-picks-table { list-style: none; margin: 0; padding: 0; }
.otl-picks-games { display: flex; flex-direction: column; gap: var(--ot-space-4); margin: var(--ot-space-3) 0; }
/* A game's two buttons are always as wide as each other: side by side where each has room for
   a long name, else one over the other (a phone). */
.otl-picks-games [role="group"] { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 16em), 1fr)); gap: var(--ot-space-2); }
.ots-frame .otl-picks-games button { min-width: 0; display: flex; align-items: center; justify-content: center; gap: var(--ot-space-1); min-height: 48px; padding: var(--ot-space-2); margin: 0; border: 1px solid var(--ot-grid); border-radius: var(--ot-radius-md); background: transparent; color: var(--ot-text); font: inherit; white-space: normal; overflow-wrap: anywhere; cursor: pointer; }
.ots-frame .otl-picks-games button[aria-pressed="true"] { background: var(--ot-raised); border-color: var(--ot-series-1); box-shadow: inset 0 0 0 1px var(--ot-series-1); font-weight: 700; }
.otl-picks-games svg, .otl-picks-games .ot-disc { flex-shrink: 0; }
/* The disc beside the name. The buttons are as wide as their words, so the two teams of a
   game go one under the other where they don't fit side by side. */
.otl-picks-side { display: flex; align-items: center; justify-content: center; gap: var(--ot-space-1); max-width: 100%; }
.otl-picks-acts { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); margin: 0 0 var(--ot-space-3); }
.ots-frame .otl-picks-acts button { max-width: 100%; margin: 0; white-space: normal; }
.otl-picks-table li { display: grid; grid-template-columns: 1.6rem auto minmax(0, 1fr) auto auto; align-items: center; gap: var(--ot-space-2); padding: var(--ot-space-2) 0; }
.otl-picks-table li[data-cut] { border-bottom: 2px solid var(--ot-text-2); }
.otl-picks-table li[data-mine] .otl-team-name { color: var(--ot-accent-text); }
.otl-picks-table .otl-team-sub { display: block; }
.otl-picks-move { color: var(--ot-muted); font-size: var(--ot-text-sm); white-space: nowrap; }
@media (max-width: 480px) {
  /* A phone: the record stays beside the name. A row that moved puts its move and record
     under the name, which keeps the row's width. */
  .otl-picks-table li { grid-template-columns: 1.6rem auto minmax(0, 1fr) auto; row-gap: 0; }
  .otl-picks-move:not([data-way]) { display: none; }
  .otl-picks-table li:has(.otl-picks-move[data-way]) .otl-team-words { grid-column: 3 / -1; }
  .otl-picks-move[data-way] { grid-column: 3; grid-row: 2; }
  .otl-picks-table li:has(.otl-picks-move[data-way]) .otl-fig-num { grid-column: 4; grid-row: 2; }
}
/* Large text: the record beside the name would squeeze it, so it goes under. */
.otl-picks-table { container-type: inline-size; }
@container (max-width: 12em) { .otl-picks-table li .otl-team-words { grid-column: 3 / -1; } .otl-picks-table li .otl-fig-num { grid-column: 4; grid-row: 2; } }
/* Once the playoffs are on there is nothing ahead to show: the chart and the list take the two
 * columns themselves. */
.otl-odds-ahead:empty { display: none; }
.otl-odds-ahead:empty + .otl-odds-chart { display: contents; }
.otl-legend { display: flex; flex-direction: column; }
.ots-frame .otl-legend button { display: flex; align-items: center; gap: var(--ot-space-3); width: calc(100% + 2 * var(--ot-space-2)); min-height: 48px; padding: var(--ot-space-2); margin: 0 calc(-1 * var(--ot-space-2)); box-sizing: border-box; border: 0; border-radius: var(--ot-radius-md); background: transparent; color: var(--ot-text); font: inherit; text-align: left; white-space: normal; cursor: pointer; }
.ots-frame .otl-legend button:hover { background: var(--ot-raised); }
.ots-frame .otl-legend button[aria-pressed="true"] { background: var(--ot-raised); box-shadow: inset 3px 0 0 var(--ot-series-2); }
.otl-legend button[aria-pressed="true"] .otl-meter > span { background: var(--ot-series-2); }
@media (forced-colors: active) { .ots-frame .otl-legend button[aria-pressed="true"] { border: 3px solid Highlight; } }
.otl-legend .otl-fig-num { min-width: 44px; text-align: right; }
.ots-card .otl-group + .otl-swings { margin-top: var(--ot-space-2); }
.otl-swings { list-style: none; margin: 0 0 var(--ot-space-2); padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); color: var(--ot-text-2); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otl-swings li { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 32px; }
.otl-details summary { min-height: var(--ot-control); display: flex; align-items: center; cursor: pointer; color: var(--ot-link); }
.otl-scroll { position: relative; overflow-x: auto; }
.otl-odds-table th, .otl-odds-table td { white-space: nowrap; }
.otl-odds-table td.num { text-align: right; }
.otl-left .otl-meter { max-width: 14rem; }
.otl-left .otl-place .otl-fig-under { font-family: var(--ot-font); font-weight: 600; }
.otl-left-now { display: inline-flex; align-items: center; gap: var(--ot-space-1); min-height: var(--ot-control); font-size: var(--ot-text-sm); font-weight: 600; text-decoration: none; white-space: nowrap; }
.otl-now { display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: center; gap: var(--ot-space-3) var(--ot-space-5); }
.otl-now-about { grid-column: 1 / -1; display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; color: var(--ot-text-2); font-size: var(--ot-text-sm); font-weight: 600; overflow-wrap: anywhere; text-wrap: balance; }
.otl-now-num { font-family: var(--ot-font-head); font-size: min(var(--ot-text-big), 16vw); line-height: .9; font-weight: 700; color: var(--ot-text); white-space: nowrap; font-variant-numeric: tabular-nums; }
.otl-now-text { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--ot-space-1) var(--ot-space-5); min-width: 0; color: var(--ot-text-2); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otl-now-move { flex: 1 0 100%; font-weight: 650; }
.otl-now-move[data-way="up"] { color: var(--ot-good); }
.otl-now-move[data-way="down"] { color: var(--ot-bad); }
.otl-now-bar { grid-column: 1 / -1; }
@media ${WIDE_FROM} {
  .otl-now { column-gap: var(--ot-space-8); }
  .otl-now-num { grid-row: 2 / span 2; font-size: var(--ot-text-giant); }
  .otl-now-text:last-child { grid-row: 2 / span 2; }
  .otl-now-text { font-size: var(--ot-text-base); }
  .otl-now-fact .otl-fig-num { font-size: var(--ot-text-xl); }
  .otl-now-bar { grid-column: 2; }
}
.otl-now-none { margin: 0; color: var(--ot-text-2); }
.ots-frame .otl-odds-table th[scope="row"] { position: sticky; left: 0; min-width: 84px; max-width: 132px; background: var(--ot-surface); text-align: left; white-space: normal; overflow-wrap: break-word; }
.otl-odds-table thead th:first-child { box-sizing: border-box; position: sticky; left: 0; background: var(--ot-surface); }
.otl-bk { margin-top: var(--ot-space-4); }
.ots-card .otl-bk-title { margin: var(--ot-space-5) 0 0; font-size: var(--ot-text-md); }
.ots-card .otl-bk-title + .otl-bk { margin-top: var(--ot-space-2); }
.otl-bk-list + .otl-bk-out { margin-top: var(--ot-space-3); padding-top: var(--ot-space-3); border-top: 1px solid var(--ot-line); font-size: var(--ot-text-sm); }
.otl-bk-out { margin: 0 0 var(--ot-space-2); padding: 0; list-style: none; }
.otl-bk-out { color: var(--ot-text-2); overflow-wrap: anywhere; }
.otl-bk-out li { margin-bottom: 2px; }
`;
