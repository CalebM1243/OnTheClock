import { BARS_CSS } from "./DivergingBars";
/** Draft-vs-reality charts: amber for beating the slot, blue for falling short (also
 * told apart by fill, not by color alone). */
export const DRAFT_CSS = `${BARS_CSS}

.otv-chart { width: 100%; height: auto; display: block; margin: 0 0 12px; }
.otv-axis { stroke: #5a6676; stroke-width: 1; }
.otv-grid { stroke: #2a323d; stroke-width: 1; }
.otv-label, .otv-value, .otv-tick { fill: #cfd6df; font-size: 12px; font-variant-numeric: tabular-nums; }
.otv-good { fill: #ffb224; }
.otv-bad { fill: #6aa7ff; }
.otv-curve { stroke: #eef1f5; stroke-width: 2; stroke-dasharray: 6 4; }
.otv-dot-good { fill: #ffb224; stroke: #1a1408; stroke-width: 0.5; }
.otv-dot-bad { fill: none; stroke: #6aa7ff; stroke-width: 1.5; }
.otv-keeper { fill: #7d8794; }
`;
