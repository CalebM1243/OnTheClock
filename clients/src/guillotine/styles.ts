/** The guillotine calculator's own styles, on the dashboard's. */
export const GUILLOTINE_CSS = `
.otgl-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-2) var(--ot-space-3); }
.otgl-fields label { position: relative; display: block; min-width: 0; }
.otgl-fields span { position: absolute; left: var(--ot-space-3); top: 6px; color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 600; pointer-events: none; }
.ots-frame .otgl-fields label > input[type="text"] { width: 100%; max-width: none; box-sizing: border-box; min-height: 52px; margin: 0; padding: 20px var(--ot-space-3) 4px; border: 1px solid var(--ot-field); border-radius: var(--ot-radius-md); background: var(--ot-inset); color: var(--ot-text); font: inherit; font-size: var(--ot-text-md); font-variant-numeric: tabular-nums; }
@media (min-width: 760px) { .otgl-fields { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
.otgl-answer p { margin: 0; }
.otgl-big { color: var(--ot-text); font-size: var(--ot-text-lg); font-weight: 650; }
.otgl-big strong { font-size: var(--ot-text-display); line-height: 1.1; margin-right: 4px; }
.otgl-bar { display: block; height: 8px; margin: var(--ot-space-2) 0; border-radius: var(--ot-radius-sm); background: var(--ot-line); overflow: hidden; }
.otgl-bar i { display: block; height: 100%; background: var(--ot-accent-mark); }
.otgl-why { color: var(--ot-text); }
.ots-frame .otgl-note { margin: 0 0 var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otgl-answer .otgl-note { margin: 0; }
.otgl-guide { display: inline-flex; align-items: center; min-height: 44px; }
.ot-next .ot-btn { min-height: 44px; }
.ots-frame .otgl-table { width: 100%; border-collapse: collapse; font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.ots-frame .otgl-table th, .ots-frame .otgl-table td { padding: var(--ot-space-2) 2px; border-top: 1px solid var(--ot-line); text-align: right; letter-spacing: 0; text-transform: none; }
.ots-frame .otgl-table th:first-child { text-align: left; }
.ots-frame .otgl-table thead th { border-top: 0; color: var(--ot-muted); }
.ots-frame .otgl-table th[data-near="true"] { color: var(--ot-text); font-weight: 700; text-decoration: underline; text-underline-offset: 3px; }
.ots-frame .otgl-table td[data-near="true"] { background: var(--ot-raised); color: var(--ot-text); font-weight: 700; outline: 2px solid var(--ot-line-strong); outline-offset: -2px; }
@media (forced-colors: active) { .otgl-bar i { forced-color-adjust: none; background: CanvasText; } .ots-frame .otgl-table td[data-near="true"] { outline: 2px solid Highlight; } }
`;
