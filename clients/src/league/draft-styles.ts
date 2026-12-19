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
.otv-curve { stroke: #cfd6df; stroke-width: 1.5; stroke-dasharray: 6 4; }
.otv-callout { fill: #f4f6f9; font-size: 12px; font-weight: 600; paint-order: stroke; stroke: #161b22; stroke-width: 3px; }
.otc-axis-title { margin: 2px 0 10px; text-align: center; font-size: 12px; color: #a7b1bf; }
.otv-dot-good { fill: #ffb224; stroke: #161b22; stroke-width: 1.5; }
.otv-dot-bad { fill: #161b22; stroke: #4d8ff0; stroke-width: 2; }
.otv-keeper { fill: #7d8794; }
`;
