import { WIDE_FROM } from "../site/wide";
import { CHARTKIT_CSS } from "./chartkit.styles";
import { RESULT_BOARD_CSS } from "./result-board.styles";
/** Draft-vs-reality: green for beating the slot, red for falling short, always beside a
 * signed number (never color alone). */
export const DRAFT_CSS = `${CHARTKIT_CSS}
${RESULT_BOARD_CSS}
.otv-grid { stroke: var(--ot-grid); stroke-width: 1; }
.otv-tick { fill: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otv-curve { stroke: var(--ot-text); stroke-width: 2; stroke-dasharray: 6 4; }
.otv-dot-good { fill: var(--ot-gain); stroke: var(--ot-surface); stroke-width: 0.5; }
.otv-dot-bad { fill: none; stroke: var(--ot-loss); stroke-width: 1.5; }
.otv-keeper { fill: var(--ot-faint); }
/* One line: where he went, then his team, whose name gives way first. */
.otv-by { display: flex; align-items: center; gap: 4px; min-width: 0; }
.otv-by > .otl-whole { flex: none; }
@container (max-width: 14em) { .otv-by { flex-wrap: wrap; } }
.otv-by .ots-team { --d: 18px; }
.otv-picks .op-lead { margin: 0; }
/* Beside a round number the name needs the room: the points go on two lines. */
@media (max-width: 520px) {
  .otv-picks .otl-place ~ .otl-fig .otl-fig-under { max-width: 5.5rem; white-space: normal; }
}
.otv-by-team { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otv-pick { color: var(--ot-text-2); }
.otv-both { display: flex; flex-wrap: wrap; column-gap: var(--ot-space-4); }
.otl-foldcard[open] > .otc-chartbox { margin-top: var(--ot-space-3); }
.otv-yours { display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: center; gap: var(--ot-space-3) var(--ot-space-5); }
.ots-card .otv-yours-who { grid-column: 1 / -1; display: flex; align-items: center; gap: var(--ot-space-2); margin: 0; color: var(--ot-text-2); font-size: var(--ot-text-sm); font-weight: 600; }
.ots-card .otv-yours-sub { margin: 0; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otv-yours-sub > strong { display: block; color: var(--ot-text); font-size: var(--ot-text-md); }
.otv-picks .op-lead { margin: 0; }
.otv-yours > .otv-picks { grid-column: 1 / -1; padding-top: var(--ot-space-3); border-top: 1px solid var(--ot-line); }
.otv-grade { font-size: var(--ot-text-title); line-height: 1; }
.otv-grade[data-grade="A"] { color: var(--ot-good); }
.otv-grade[data-grade="D"], .otv-grade[data-grade="F"] { color: var(--ot-bad); }
.otv-yours > .otv-yours-grade { font-family: var(--ot-font-head); font-size: var(--ot-text-big); line-height: .9; }
@media ${WIDE_FROM} {
  .otv-yours { grid-template-columns: auto minmax(0, 1fr) minmax(0, 1.6fr); column-gap: var(--ot-space-8); }
  .otv-yours > .otv-yours-who { grid-column: 1 / 3; }
  .otv-yours > .otv-yours-grade { font-size: var(--ot-text-giant); }
  .otv-yours > .otv-picks { grid-area: 1 / 3 / span 2 / auto; padding: 0; border: 0; }
}
`;
