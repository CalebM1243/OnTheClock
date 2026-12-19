import { BARS_CSS } from "./DivergingBars";
/** The Luck tab's styles. */
export const LUCK_CSS = `${BARS_CSS}

.otl-luckcards { display: grid; gap: 10px; grid-template-columns: 1fr 1fr; margin-bottom: 14px; }
@media (max-width: 640px) { .otl-luckcards { grid-template-columns: 1fr; } }
.otl-luckcard { display: flex; flex-direction: column; gap: 2px; padding: 12px 14px; border-radius: 12px; background: #0f1318; border: 1px solid #2a323d; }
.otl-luckcard span { font-size: 13px; color: #a7b1bf; }
.otl-luckcard strong { font-size: 20px; }
.otl-luckcard small { font-size: 13px; color: #cfd6df; }
.otl-lucky { border-left: 4px solid #ffb224; }
.otl-unlucky { border-left: 4px solid #4d8ff0; }
.otl-chart { width: 100%; height: auto; display: block; }
.otl-axis { stroke: #3a4452; stroke-width: 1; }
.otl-label, .otl-value { fill: #cfd6df; font-size: 12px; font-variant-numeric: tabular-nums; }
.otl-bar-lucky { fill: #ffb224; }
.otl-bar-unlucky { fill: #4d8ff0; }
.otl-line-other { stroke: #4a5361; stroke-width: 1.5; }
.otl-line-lucky { stroke: #ffb224; stroke-width: 3; }
.otl-line-unlucky { stroke: #4d8ff0; stroke-width: 3; }
.otl-lucktable td.num, .otl-lucktable th:not(:first-child) { text-align: right; font-variant-numeric: tabular-nums; }
.otl-lucktable td.num { white-space: nowrap; }
.otc-scroll { overflow-x: auto; max-width: 100%; }
.otl-lucktable th, .otl-lucktable td { overflow-wrap: normal; }
.otl-lucktable th:first-child, .otl-lucktable td:first-child { min-width: 9em; }
.otl-lucktable th { white-space: nowrap; }
`;
