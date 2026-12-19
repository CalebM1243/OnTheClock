import { BARS_CSS } from "./DivergingBars";
/** Draft-vs-reality charts: green for beating the slot, red for falling short, always
 * beside a signed number and on either side of the zero line (never colour alone). */
export const DRAFT_CSS = `${BARS_CSS}


.otv-chart { width: 100%; height: auto; display: block; margin: 0 0 var(--ot-space-3); }
.otv-axis { stroke: var(--ot-axis); stroke-width: 1; }
.otv-grid { stroke: var(--ot-grid); stroke-width: 1; }
.otv-label, .otv-value, .otv-tick { fill: var(--ot-chart-label); font-size: 12px; font-variant-numeric: tabular-nums; }
.otv-good { fill: var(--ot-gain); }
.otv-bad { fill: var(--ot-loss); }
.otv-curve { stroke: var(--ot-text); stroke-width: 2; stroke-dasharray: 6 4; }
.otv-dot-good { fill: var(--ot-gain); stroke: var(--ot-bg); stroke-width: 0.5; }
.otv-dot-bad { fill: none; stroke: var(--ot-loss); stroke-width: 1.5; }
.otv-keeper { fill: var(--ot-faint); }
`;
