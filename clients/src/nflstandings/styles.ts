/** The standings page's own styles. */
export const STANDINGS_CSS = `
.onf-year { margin: var(--ot-space-3) 0 var(--ot-space-2); font-size: var(--ot-text-lg); }
.onf-views { margin-bottom: var(--ot-space-3); }
.onf-grid { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); }
.onf-scroll { position: relative; overflow-x: auto; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: var(--ot-raised); }
.onf-table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.onf-table caption { text-align: left; font-weight: 700; padding: var(--ot-space-2); position: sticky; left: 0; }
.onf-table th, .onf-table td { padding: var(--ot-space-1) var(--ot-space-2); border-top: 1px solid var(--ot-line); text-align: center; white-space: nowrap; vertical-align: middle; }
.onf-table thead th { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.onf-table tr > th:first-child { position: sticky; left: 0; z-index: 1; background: var(--ot-raised); text-align: left; min-width: 9.5em; }
.onf-club { display: flex; align-items: center; gap: var(--ot-space-2); font-weight: 700; }
.onf-club small, .onf-next { font-weight: 400; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.onf-next { display: block; }
.onf-place { min-width: 1.4em; color: var(--ot-muted); font-weight: 400; }
.onf-mine { display: inline-block; width: 8px; height: 8px; margin-left: var(--ot-space-1); border-radius: 50%; background: var(--ot-accent-mark); }
.onf-note { color: var(--ot-muted); font-size: var(--ot-text-sm); }
@media (forced-colors: active) { .onf-mine { background: CanvasText; forced-color-adjust: none; } }
`;
