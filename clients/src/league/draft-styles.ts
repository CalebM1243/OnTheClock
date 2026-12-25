import { CHARTKIT_CSS } from "./chartkit";
/** Draft-vs-reality: green for beating the slot, red for falling short, always beside a
 * signed number (never color alone). */
export const DRAFT_CSS = `${CHARTKIT_CSS}
.otv-grid { stroke: var(--ot-grid); stroke-width: 1; }
.otv-tick { fill: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otv-curve { stroke: var(--ot-text); stroke-width: 2; stroke-dasharray: 6 4; }
.otv-dot-good { fill: var(--ot-gain); stroke: var(--ot-surface); stroke-width: 0.5; }
.otv-dot-bad { fill: none; stroke: var(--ot-loss); stroke-width: 1.5; }
.otv-keeper { fill: var(--ot-faint); }
.otv-pick { color: var(--ot-text-2); }
.otv-grade { font-size: var(--ot-text-title); line-height: 1; }
.otv-grade[data-grade="A"] { color: var(--ot-good); }
.otv-grade[data-grade="D"], .otv-grade[data-grade="F"] { color: var(--ot-bad); }
`;
