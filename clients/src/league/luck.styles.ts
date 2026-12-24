import { BARS_CSS } from "./DivergingBars";
/** The Luck tab's styles. */
export const LUCK_CSS = `${BARS_CSS}

.otl-luckcards { display: grid; gap: 10px; grid-template-columns: 1fr 1fr; margin-bottom: 14px; }
@media (max-width: 640px) { .otl-luckcards { grid-template-columns: 1fr; } }
.otl-luckcard { display: flex; flex-direction: column; gap: 2px; padding: 12px 14px; border-radius: var(--ot-radius-lg); background: var(--ot-inset); border: 1px solid var(--ot-line); }
.otl-luckcard span { font-size: var(--ot-text-sm); color: var(--ot-muted); }
.otl-luckcard strong { font-size: var(--ot-text-lg); }
.otl-luckcard small { font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.otl-lucky { border-left: 4px solid var(--ot-accent-mark); }
.otl-unlucky { border-left: 4px solid var(--ot-series-2); }
.otl-chart { width: 100%; height: auto; display: block; }
.otl-axis { stroke: var(--ot-axis); stroke-width: 1; }
.otl-label, .otl-value { fill: var(--ot-text-2); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otl-bar-lucky { fill: var(--ot-accent-mark); }
.otl-bar-unlucky { fill: var(--ot-series-2); }
.otl-line-other { stroke: var(--ot-axis); stroke-width: 1.5; }
.otl-line-lucky { stroke: var(--ot-accent-mark); stroke-width: 3; }
.otl-line-unlucky { stroke: var(--ot-series-2); stroke-width: 3; }
.otl-lucktable td.num, .otl-lucktable th:not(:first-child) { text-align: right; font-variant-numeric: tabular-nums; }
.otl-lucktable td.num { white-space: nowrap; }
.otc-scroll { overflow-x: auto; max-width: 100%; }
.otl-lucktable th, .otl-lucktable td { overflow-wrap: normal; }
.otl-lucktable th:first-child, .otl-lucktable td:first-child { min-width: 9em; }
.otl-lucktable th { white-space: nowrap; }
`;
