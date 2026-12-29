/** The "What each round gives" page (RoundsApp.tsx). */
export const ROUNDS_CSS = `
.otro-controls { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); }
.otro-controls .ot-seg button { min-height: 44px; }
.otro-scoring { display: flex; align-items: center; gap: var(--ot-space-3); }
.otro-said { font-weight: 700; }
.otro-note { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otro-note a { display: inline-flex; align-items: center; min-width: 44px; min-height: 44px; }
.otro-table { width: 100%; border-collapse: collapse; table-layout: fixed; }
.otro-table th, .otro-table td { padding: 2px; }
.otro-table td { padding: 4px 0; }
.otro-table tbody th { padding-right: 6px; }
.otro-table thead th { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otro-table tbody th { width: 30%; text-align: left; font-size: var(--ot-text-sm); font-weight: 600; }
.otro-table thead th:first-child { width: 30%; }
.otro-table td { text-align: center; }
.otro-mine { display: block; color: var(--ot-accent-mark); font-weight: 700; }
.otro-table tr[data-mine] th { border-left: 3px solid var(--ot-accent-mark); padding-left: var(--ot-space-2); }
/* Too narrow for the round beside four numbers (very large text): the round takes its own
   line, and the numbers share the next. */
.otro-fit { container-type: inline-size; }
@container (max-width: 14rem) {
  .otro-table, .otro-table thead, .otro-table tbody { display: block; }
  .otro-table tr { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .otro-table tbody th, .otro-table tr > [colspan] { grid-column: 1 / -1; width: auto; }
  .otro-table thead th:first-child { display: none; }
}
.otro-cell { width: 100%; min-height: 44px; padding: 0 2px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-sm); background: color-mix(in srgb, var(--ot-accent-mark) calc(var(--share) * 45%), transparent); color: var(--ot-text); font: inherit; font-variant-numeric: tabular-nums; font-weight: 700; cursor: pointer; }
.otro-cell[data-few] { color: var(--ot-muted); font-weight: 400; font-size: var(--ot-text-sm); }
.otro-cell[aria-expanded="true"] { border: 2px solid var(--ot-text); }
.otro-none { color: var(--ot-muted); }
.otro-names { padding: var(--ot-space-3) 0; text-align: left; }
.otro-two { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: var(--ot-space-3); }
.otro-names h3 { margin: 0; font-size: var(--ot-text-sm); color: var(--ot-muted); }
.otro-names ul { list-style: none; margin: 0; padding: 0; }
.otro-names li { display: flex; align-items: center; gap: var(--ot-space-3); padding: var(--ot-space-2) 0; }
.otro-who { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otro-who a { display: inline-flex; align-items: center; min-height: 44px; min-width: 44px; color: var(--ot-text); font-weight: 700; }
`;
