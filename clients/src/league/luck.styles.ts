import { BARS_CSS } from "./DivergingBars";
/** The Luck tab's styles. */
export const LUCK_CSS = `${BARS_CSS}

.otl-line-other { stroke: var(--ot-axis); stroke-width: 1.5; }
.otl-line-lucky { stroke: var(--ot-gain); stroke-width: 3; }
.otl-line-unlucky { stroke: var(--ot-loss); stroke-width: 3; }
.otl-lucktable td.num, .otl-lucktable th:not(:first-child) { text-align: right; font-variant-numeric: tabular-nums; }
.otl-lucktable td.num { white-space: nowrap; }
.otc-scroll { overflow-x: auto; max-width: 100%; }
.otl-lucktable th, .otl-lucktable td { overflow-wrap: normal; }
.otl-lucktable th:first-child, .otl-lucktable td:first-child { min-width: 9em; }
.otl-lucktable th { white-space: nowrap; }
.otl-lucktable th:first-child, .otl-lucktable td:first-child { position: sticky; left: 0; background: var(--ot-surface); }
`;
