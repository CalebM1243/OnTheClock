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
/* One line: where he went, then his team, whose name gives way first. */
.otv-by { display: flex; align-items: center; gap: 4px; min-width: 0; }
.otv-by .ots-team { --d: 18px; }
.otv-picks .op-lead { margin: 0; }
/* Beside a round number the name needs the room: the points go on two lines. */
@media (max-width: 520px) {
  .otv-picks .otl-place ~ .otl-fig .otl-fig-under { max-width: 5.5rem; white-space: normal; }
}
.otv-by-team { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otv-pick { color: var(--ot-text-2); }
.otv-grade { font-size: var(--ot-text-title); line-height: 1; }
.otv-grade[data-grade="A"] { color: var(--ot-good); }
.otv-grade[data-grade="D"], .otv-grade[data-grade="F"] { color: var(--ot-bad); }
`;
