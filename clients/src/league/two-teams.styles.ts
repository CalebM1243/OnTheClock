/** "Two teams": the two heads, and rows whose bars grow out from the middle. */
export const TWO_TEAMS_CSS = `
.ot2-heads { max-width: 760px; margin-inline: auto; display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: var(--ot-space-4); margin-bottom: var(--ot-space-4); }
.ot2-head { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-2); min-width: 0; text-align: center; }
.ot2-head select { width: 100%; }
.ots-card .ot2-table { display: table; max-width: 760px; margin: var(--ot-space-2) auto 0; width: 100%; table-layout: fixed; border-collapse: collapse; font-variant-numeric: tabular-nums; }
.ot2-table th, .ot2-table td { padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); vertical-align: bottom; }
.ot2-table thead th { border-top: 0; }
.ots-card .ot2-label { width: 36%; padding-inline: var(--ot-space-1); font-size: var(--ot-text-sm); font-weight: 600; text-align: center; white-space: normal; overflow-wrap: anywhere; }
.ot2-label span { display: block; color: var(--ot-text-2); font-weight: 400; }
.ot2-value { display: flex; align-items: baseline; gap: var(--ot-space-1); color: var(--ot-text-2); }
.ot2-table td[data-side="a"] .ot2-value { justify-content: flex-end; }
.ot2-bar { display: flex; height: 6px; margin-top: var(--ot-space-1); }
.ot2-table td[data-side="a"] .ot2-bar { justify-content: flex-end; }
.ot2-bar i { border-radius: var(--ot-radius-sm); background: var(--ot-line); }
.ot2-table td[data-better] .ot2-value { color: var(--ot-text); font-weight: 700; }
.ot2-table td[data-better] .ot2-bar i { background: var(--ot-accent-mark); }
.ots-card .ot2-series { max-width: 760px; margin: var(--ot-space-4) auto 0; }
/* Larger text on a phone leaves no room for three columns: each figure's name goes on a line
 * of its own, over the two sides. The width is counted in the text's size, which grows. */
.ot2-rows { container-type: inline-size; }
@container (max-width: 16rem) {
  .ots-card .ot2-table, .ot2-table tbody { display: block; }
  .ot2-table tr { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 0 var(--ot-space-3); border-top: 1px solid var(--ot-line); }
  .ots-card .ot2-table th, .ots-card .ot2-table td { border: 0; }
  .ots-card .ot2-label { grid-column: 1 / -1; grid-row: 1; width: auto; padding-bottom: 0; }
  .ot2-table td[data-side="a"] { grid-column: 1; grid-row: 2; }
  .ot2-table td[data-side="b"] { grid-column: 2; grid-row: 2; }
}
.ot2-actions { max-width: 760px; margin: var(--ot-space-4) auto 0; }
.ot2-actions .ot-btn { max-width: 100%; white-space: normal; }
`;
