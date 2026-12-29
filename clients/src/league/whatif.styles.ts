import { WIDE_FROM } from "../site/wide";

/** The What if tab's own styles (after the league page's shared ones). */
export const WHATIF_CSS = `
.ots-card .otw-finding { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-xl); font-weight: 700; line-height: 1.2; color: var(--ot-text); text-wrap: pretty; overflow-wrap: anywhere; }
.ots-card .otw-you { margin: var(--ot-space-2) 0 0; color: var(--ot-text-2); }
.ots-frame .otw-table { display: table; width: 100%; margin: 0; border-collapse: collapse; }
.ots-frame .otw-table :is(th, td) { padding: 6px 0; border: 0; background: none; text-align: left; vertical-align: middle; font-size: var(--ot-text-md); font-weight: 400; text-transform: none; letter-spacing: 0; white-space: normal; }
.ots-frame .otw-table thead th { padding-top: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; }
.ots-frame .otw-table tbody tr { border-top: 1px solid var(--ot-line); height: 48px; }
.ots-frame .otw-table :is(thead th:nth-child(n + 2), .otw-was, .otw-now) { padding-left: var(--ot-space-3); text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.ots-frame .otw-table .otw-place { width: 32px; color: var(--ot-text-2); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.otw-team { display: flex; align-items: center; gap: var(--ot-space-3); min-width: 0; }
.ots-frame .otw-table .otw-was { color: var(--ot-text-2); }
.ots-frame .otw-table .otw-now { color: var(--ot-muted); }
.ots-frame .otw-table [data-changed] .otw-now { color: var(--ot-text); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.ots-frame .otw-table .otw-now[data-tone="up"] { color: var(--ot-good); }
.ots-frame .otw-table .otw-now[data-tone="down"] { color: var(--ot-bad); }
.ots-frame .otw-table tbody .otw-line { height: auto; border-top: 2px dashed var(--ot-accent-line); }
.ots-frame .otw-table .otw-line td { padding: var(--ot-space-2) 0; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; }
.otw-line + tr { border-top: 0; }
@media (max-width: 360px) { .otw-table .ots-team { display: none; } }
/* So does large text. */
.ots-card:has(> .otw-table) { container-type: inline-size; }
@container (max-width: 17em) { .otw-table .ots-team { display: none; } .ots-frame .otw-table .otw-place { width: 24px; } .ots-frame .otw-table :is(thead th:nth-child(n + 2), .otw-was, .otw-now) { padding-left: var(--ot-space-2); } .ots-frame .otw-table thead th:nth-child(n + 2) { white-space: normal; } .ots-frame .otw-table :is(th, td) { font-size: min(var(--ot-text-md), 5.5vw); } .ots-frame .otw-table :is(thead th, .otl-team-sub) { font-size: min(var(--ot-text-sm), 4.5vw); } }
/* The switches stay beside the standings they change. */
@media ${WIDE_FROM} { .otl-page > .otw-switches { position: sticky; top: var(--ot-space-4); } }
.otw-trade { display: flex; align-items: center; gap: var(--ot-space-3); width: 100%; min-height: 44px; cursor: pointer; }
.otl-whatif-trades > .otw-item { display: block; padding: var(--ot-space-3) 0; }
.otw-item .otl-sides { margin: var(--ot-space-2) 0; }
.otw-item .otl-refresh { margin-top: var(--ot-space-2); }
.ots-card .otw-changed, .ots-card ul.otw-changed { list-style: none; margin: var(--ot-space-1) 0 0; padding: 0; }
.ots-card .otw-flips { margin: 0; padding-left: 1.2em; color: var(--ot-text-2); }
/* A checkbox drawn as a switch: on means the trade counts. */
.otw-trade input { appearance: none; position: relative; flex: none; width: 44px; height: 26px; margin: 0; border-radius: var(--ot-radius-pill); border: 1px solid var(--ot-field); background: var(--ot-raised); cursor: pointer; transition: background .15s; }
.otw-trade input::after { content: ""; position: absolute; top: 3px; left: 3px; width: 18px; height: 18px; border-radius: 50%; background: var(--ot-muted); transition: transform .15s; }
.otw-trade input:checked { background: var(--ot-text); border-color: var(--ot-text); }
.otw-trade input:checked::after { transform: translateX(18px); background: var(--ot-bg); }
.otw-trade input:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
@media (prefers-reduced-motion: reduce) { .otw-trade input, .otw-trade input::after { transition: none; } }
.otw-views { margin-bottom: var(--ot-space-3); }
.ots-card .otw-yours { list-style: none; margin: 0; padding: 0; }
.otw-yours li { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 44px; border-top: 1px solid var(--ot-line); }
.otw-yours li:first-child { border-top: 0; }
.otw-yours .otw-whose { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.otw-yours strong { font-variant-numeric: tabular-nums; white-space: nowrap; }
.otw-yours li[data-real] .otw-whose { font-weight: 700; }
/* On a laptop the weeks stand beside the standings, after them as on a phone for a reader. */
@media (min-width: 900px) { .otl-page > .otw-weeks { grid-column: 2; grid-row: 2; } .otl-page > .otw-both { grid-column: 1; grid-row: 2; } }
.otw-scroll { position: relative; overflow-x: auto; }
.ots-frame .otw-swaps { display: table; width: 100%; margin: 0; border-collapse: separate; border-spacing: 0; font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.ots-frame .otw-swaps :is(th, td) { padding: var(--ot-space-1) var(--ot-space-2); border: 0; border-top: 1px solid var(--ot-line); background: none; text-align: center; vertical-align: middle; white-space: nowrap; font-size: var(--ot-text-sm); font-weight: 400; text-transform: none; letter-spacing: 0; }
.ots-frame .otw-swaps tr > th:first-child { position: sticky; left: 0; z-index: 1; background: var(--ot-surface); text-align: left; max-width: 11em; }
.ots-frame .otw-swaps tbody th .otl-team-name { max-width: 7.5em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
/* A laptop has room for whole team names. */
@media (min-width: 900px) { .ots-frame .otw-swaps tr > th:first-child { max-width: 18em; } .ots-frame .otw-swaps tbody th .otl-team-name { max-width: 14em; } }
.ots-frame .otw-swaps :is(td, thead th)[data-mine], .ots-frame .otw-swaps tbody tr[data-mine] :is(th, td) { background: var(--ot-inset); }
.ots-frame .otw-swaps td[data-real] { font-weight: 700; color: var(--ot-text); box-shadow: inset 0 -2px 0 var(--ot-accent-mark); }
@media (forced-colors: active) { .ots-frame .otw-swaps td[data-real] { border-bottom: 2px solid CanvasText; } }
@media (forced-colors: active) { .otw-trade input { appearance: auto; } .otw-trade input::after { display: none; } }
`;
