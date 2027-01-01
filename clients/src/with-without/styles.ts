/** The rows and bars the player view's fold and the page share. */
export const SPLIT_CSS = `
.otsp-list { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); margin: 0; padding: 0; list-style: none; }
.otsp-who { display: flex; align-items: center; gap: var(--ot-space-2); font-weight: 600; }
.otsp-bars { display: grid; grid-template-columns: max-content minmax(32px, 1fr) fit-content(50%); gap: var(--ot-space-1) var(--ot-space-2); align-items: center; margin: var(--ot-space-1) 0 0; font-variant-numeric: tabular-nums; font-size: var(--ot-text-sm); }
.otsp-bars dt { color: var(--ot-muted); }
.otsp-bars dd { margin: 0; }
.otsp-bar { display: block; height: 12px; border-radius: var(--ot-radius-sm); background: var(--ot-line); }
.otsp-bar[data-lit] { background: var(--ot-accent); }
.otsp-num { text-align: right; }
.otsp-use { grid-column: 2 / -1; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otsp summary { min-height: 44px; display: flex; align-items: center; cursor: pointer; font-size: var(--ot-text-sm); }
.otsp-games { width: 100%; border-collapse: collapse; font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otsp-games :is(th, td) { padding: var(--ot-space-1) 0 var(--ot-space-1) var(--ot-space-1); border-top: 1px solid var(--ot-line); text-align: right; font-weight: 400; vertical-align: top; }
.otsp-games :is(th, td):first-child { padding-left: 0; text-align: left; }
.otsp-games small { display: block; color: var(--ot-muted); }
.otsp-note { margin: var(--ot-space-2) 0 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
@media (forced-colors: active) { .otsp-bar { box-sizing: border-box; border: 1px solid CanvasText; } .otsp-bar[data-lit] { background: CanvasText; forced-color-adjust: none; } }
`;

export const WITH_WITHOUT_CSS = `
.otww { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); }
.otww-card { min-width: 0; display: grid; gap: var(--ot-space-3); }
.otww-card h2 { margin: 0; }
.otww-note { margin: 0; color: var(--ot-text-2); }
.otww-card > .ot-btn { justify-self: start; }
.otww-find { display: grid; gap: var(--ot-space-1); font-size: var(--ot-text-sm); max-width: 320px; }
.otww-find input { min-height: 44px; }
.otww-rows { grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr)); gap: var(--ot-space-4); }
.otww-rows li { display: grid; gap: var(--ot-space-1); align-content: start; }
.otww-rows .ot-btn { justify-self: start; }
.otww-mate { margin: 0; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otww-large { font-size: var(--ot-text-lg); }
.otww-large .otsp-bars { font-size: var(--ot-text-lg); }
.otww-chart { display: grid; grid-template-columns: repeat(auto-fill, minmax(32px, 1fr)); gap: var(--ot-space-2) var(--ot-space-1); margin: 0; padding: 0; list-style: none; font-variant-numeric: tabular-nums; }
.otww-chart li { display: grid; justify-items: center; gap: var(--ot-space-1); font-size: var(--ot-text-xs); }
.otww-column { display: flex; align-items: flex-end; width: 100%; height: 120px; }
.otww-column span { width: 100%; box-sizing: border-box; border-radius: var(--ot-radius-sm) var(--ot-radius-sm) 0 0; }
.otww-week { color: var(--ot-muted); }
.otww [data-side="With"]::before, .otww-column [data-side="With"] { background: var(--ot-text-2); }
.otww [data-side="Without"]::before, .otww-column [data-side="Without"] { background: var(--ot-accent); }
.otww [data-side="Neither"]::before, .otww-column [data-side="Neither"] { background: var(--ot-line); }
.otww-column [data-side]::before { content: none; }
.otww-key { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); margin: 0; padding: 0; list-style: none; font-size: var(--ot-text-sm); }
.otww-key li::before { content: ""; display: inline-block; width: 12px; height: 12px; margin-right: var(--ot-space-1); }
@media (forced-colors: active) { .otww-column span, .otww-key li::before { forced-color-adjust: none; border: 1px solid CanvasText; } .otww-column [data-side="With"], .otww-key [data-side="With"]::before { background: CanvasText; } .otww-column [data-side="Without"], .otww-key [data-side="Without"]::before { background: GrayText; } }
`;
