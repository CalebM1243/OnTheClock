/** The survivor page's own styles. A darker cell is a better chance. */
export const SURVIVOR_CSS = `
.onv-bar { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); margin: 0 0 var(--ot-space-3); }
.onv-bar [aria-pressed="true"] { background: var(--ot-text); color: var(--ot-bg); border-color: var(--ot-text); }
@media (forced-colors: active) { .onv-bar [aria-pressed="true"] { background: Highlight; color: HighlightText; border-color: Highlight; forced-color-adjust: none; } }
.onv-card { margin: 0 0 var(--ot-space-3); }
.onv-card h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-md); }
.onv-choices { list-style: none; margin: 0; padding: 0; }
.onv-choices li { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: var(--ot-space-2); padding: var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); }
.onv-choices li > span { flex: 1 1 12em; }
.onv-choices small { display: block; font-size: var(--ot-text-xs); color: var(--ot-muted); }
.onv-note { font-size: var(--ot-text-sm); color: var(--ot-muted); }
.onv-scroll { max-width: 100%; max-height: 75vh; overflow: auto; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); }
.onv-grid { border-collapse: separate; border-spacing: 0; font-size: var(--ot-text-sm); }
.onv-grid th, .onv-grid td { padding: var(--ot-space-1); border-bottom: 1px solid var(--ot-line); text-align: center; white-space: nowrap; }
.onv-grid thead th { position: sticky; top: 0; z-index: 2; background: var(--ot-raised); }
.onv-grid thead th:first-child { left: 0; z-index: 3; }
.onv-grid thead th[data-now] { box-shadow: inset 0 3px 0 var(--ot-text); }
.onv-grid tbody th { position: sticky; left: 0; z-index: 1; background: var(--ot-raised); text-align: left; }
.onv-grid tbody th img { vertical-align: middle; margin-right: var(--ot-space-1); }
.onv-grid tbody th[data-used] { text-decoration: line-through; color: var(--ot-muted); }
.onv-cell { display: flex; flex-direction: column; align-items: center; justify-content: center; min-width: 3.6em; min-height: var(--ot-control); padding: 0 var(--ot-space-1); font: inherit; color: var(--ot-text); border: 1px solid transparent; border-radius: var(--ot-radius-sm); cursor: pointer; background: color-mix(in srgb, var(--ot-text) var(--onv-shade, 0%), transparent); }
.onv-cell span { font-size: var(--ot-text-xs); }
.onv-cell[data-state="picked"] { border-color: var(--ot-text); box-shadow: 0 0 0 1px var(--ot-text); }
.onv-cell[data-state="used"] { color: var(--ot-muted); text-decoration: line-through; background: none; }
.onv-off { color: var(--ot-muted); font-size: var(--ot-text-xs); }
`;
