import { BARS_CSS } from "./DivergingBars";
/** Draft-vs-reality charts: green for beating the slot, red for falling short, always
 * beside a signed number and on either side of the zero line (never colour alone). */
export const DRAFT_CSS = `${BARS_CSS}


.otv-chart { width: 100%; height: auto; display: block; margin: 0 0 var(--ot-space-3); }
.otv-axis { stroke: var(--ot-axis); stroke-width: 1; }
.otv-grid { stroke: var(--ot-grid); stroke-width: 1; }
.otv-label, .otv-value, .otv-tick { fill: var(--ot-chart-label); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otv-good { fill: var(--ot-gain); }
.otv-bad { fill: var(--ot-loss); }
.otv-curve { stroke: var(--ot-text); stroke-width: 2; stroke-dasharray: 6 4; }
.otv-dot-good { fill: var(--ot-gain); stroke: var(--ot-bg); stroke-width: 0.5; }
.otv-dot-bad { fill: none; stroke: var(--ot-loss); stroke-width: 1.5; }
.otv-keeper { fill: var(--ot-faint); }
@media (max-width: 480px) {
  .ots-frame .otv-teams, .otv-teams tbody { display: block; }
  .otv-teams thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  .otv-teams tr { display: grid; grid-template-columns: 1fr auto auto; column-gap: var(--ot-space-3); padding: var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); }
  .ots-frame .otv-teams td { border: 0; padding: 0; text-align: left; }
  .ots-frame .otv-teams td[data-label] { grid-column: 1 / -1; color: var(--ot-text-2); }
  .otv-teams td[data-label]::before { content: attr(data-label) ": "; color: var(--ot-muted); }
}
`;
