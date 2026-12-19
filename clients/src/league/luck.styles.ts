import { BARS_CSS } from "./DivergingBars";
/** The Luck tab's styles. */
export const LUCK_CSS = `${BARS_CSS}

.otl-chart { width: 100%; height: auto; display: block; }
.otl-axis { stroke: #3a4452; stroke-width: 1; }
.otl-label, .otl-value { fill: #cfd6df; font-size: 12px; font-variant-numeric: tabular-nums; }
.otl-bar-lucky { fill: #ffb224; }
.otl-bar-unlucky { fill: #4d8ff0; }
.otl-line-other { stroke: #4a5361; stroke-width: 1.5; }
.otl-line-lucky { stroke: #ffb224; stroke-width: 2.5; }
.otl-line-unlucky { stroke: #4d8ff0; stroke-width: 2.5; }
.otl-lucktable td.num, .otl-lucktable th:not(:first-child) { text-align: right; font-variant-numeric: tabular-nums; }
.otl-lucktable td.num { white-space: nowrap; }
.otc-scroll { overflow-x: auto; max-width: 100%; }
.otl-lucktable th, .otl-lucktable td { overflow-wrap: normal; }
.otl-lucktable th:first-child, .otl-lucktable td:first-child { min-width: 9em; }
.otl-lucktable th { white-space: nowrap; }
`;
