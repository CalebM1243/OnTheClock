/** The "Weeks ahead" page's own styles (league/WeeksAhead.tsx). */
export const WEEKS_AHEAD_CSS = `
.ots-card .otl-wk-answer { margin: 0; font-size: var(--ot-text-lg); line-height: 1.4; }
.otl-wk-list { list-style: none; margin: 0; padding: 0; }
.otl-wk-list > li { border-top: 1px solid var(--ot-line); }
.otl-wk-list > li:first-child { border-top: 0; }
.otl-wk-list summary { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: var(--ot-space-1) var(--ot-space-2); min-height: 44px; padding: var(--ot-space-3) 0; line-height: 1.5; cursor: pointer; }
.otl-wk-head { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); min-width: 0; }
.otl-wk-head strong { white-space: nowrap; }
.otl-wk-faces { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-4); margin: 0 0 var(--ot-space-3); color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-wk-faces .op-lead { margin: 0; }
.otl-wk-open { padding: 1px 7px; border-radius: var(--ot-radius-sm); background: var(--ot-bad-bg); color: var(--ot-text); font-size: var(--ot-text-xs); font-weight: 600; white-space: nowrap; }
.otl-wk-points { font-weight: 700; font-variant-numeric: tabular-nums; text-align: right; }
.otl-wk-bar { grid-column: 1 / -1; height: 8px; border-radius: var(--ot-radius-pill); background: var(--ot-inset); overflow: hidden; }
.otl-wk-bar i { display: block; height: 100%; border-radius: var(--ot-radius-pill); background: var(--ot-other); }
.otl-wk-seats { list-style: none; max-width: 36em; margin: 0 0 var(--ot-space-3); padding: 0; }
/* Larger text on a narrow phone: the name takes a line of its own before it is squeezed. */
.otl-wk-seats li { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); min-height: 44px; }
.otl-wk-slot { min-width: 3.2em; color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 600; }
.otl-wk-who { display: flex; flex: 1 1 7em; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otl-wk-seats b { margin-left: auto; font-variant-numeric: tabular-nums; font-weight: 600; }
:is(#app, .ots-frame) .otl-wk-go { display: inline-flex; align-items: center; min-height: 44px; margin: var(--ot-space-2) 0; padding: 0; border: 0; background: none; color: inherit; font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otl-wk-go::after { content: ""; box-sizing: border-box; width: 7px; height: 7px; margin-left: 8px; border-right: 2px solid currentColor; border-bottom: 2px solid currentColor; transform: rotate(-45deg); }
@media (forced-colors: active) { .otl-wk-bar { border: 1px solid CanvasText; } .otl-wk-bar i { forced-color-adjust: none; background: CanvasText; } }
`;
