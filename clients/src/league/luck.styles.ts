import { BARS_CSS } from "./DivergingBars";
/** The Luck tab's styles. */
export const LUCK_CSS = `${BARS_CSS}

.otl-line-other { stroke: var(--ot-other); stroke-width: 1.5; opacity: .45; }
.otl-luckline { --line: var(--ot-gain); }
.otl-luck-unlucky { --line: var(--ot-loss); }
.otl-luck-mine { --line: var(--ot-accent-mark); }
.otl-luck-picked { --line: var(--ot-series-2); }
.otl-luckline path { stroke: var(--line); stroke-width: 3; stroke-linejoin: round; stroke-linecap: round; }
.otl-luck-picked path { stroke-dasharray: 8 4; }
.otl-luckline circle { fill: var(--line); }
.otl-luckline text { fill: var(--ot-text-2); font-size: var(--ot-text-xs); font-weight: 700; }
.otl-luckpick { display: flex; flex-wrap: wrap; gap: 0 2px; margin: 0 -8px; }
.ots-frame .otl-luckpick button { display: grid; place-items: center; width: 44px; height: 44px; min-height: 44px; padding: 0; border: 0; border-radius: var(--ot-radius-md); background: transparent; box-shadow: none; cursor: pointer; }
.ots-frame .otl-luckpick button:hover { background: var(--ot-raised); }
.ots-frame .otl-luckpick button[aria-pressed="true"] { background: var(--ot-raised); box-shadow: inset 0 -3px 0 var(--ot-series-2); }
@media (forced-colors: active) { .ots-frame .otl-luckpick button[aria-pressed="true"] { border: 3px solid Highlight; } }
.otl-lucktable td.num, .otl-lucktable th:not(:first-child) { text-align: right; font-variant-numeric: tabular-nums; }
.otl-lucktable td.num { white-space: nowrap; }
/* Room at the edge for the ring round your own team's circle. */
.otc-scroll { overflow-x: auto; margin: 0 -4px; padding: 0 4px; }
.otl-lucktable th, .otl-lucktable td { overflow-wrap: normal; }
.otl-lucktable th:first-child, .otl-lucktable td:first-child { min-width: 9em; }
.otl-lucktable th { white-space: nowrap; }
.otl-lucktable th:first-child, .otl-lucktable td:first-child { position: sticky; left: 0; background: var(--ot-surface); }
`;
