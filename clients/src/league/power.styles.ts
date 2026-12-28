import { WIDE_FROM } from "../site/wide";
import { STRENGTHS_CSS } from "./strengths.styles";

export const POWER_CSS = `${STRENGTHS_CSS}
/* With large text the chart takes a line of its own. */
.otl-yours { display: flex; flex-wrap: wrap; gap: var(--ot-space-3) var(--ot-space-5); align-items: flex-end; padding-bottom: var(--ot-space-4); border-bottom: 1px solid var(--ot-line); }
.ots-card .otl-yours-place { display: flex; flex-direction: column; align-items: flex-start; gap: var(--ot-space-2); margin: 0; }
.otl-yours-who { display: flex; align-items: center; gap: var(--ot-space-2); color: var(--ot-text-2); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-yours-place > strong { font-family: var(--ot-font-head); font-size: min(var(--ot-text-big), 18vw); line-height: .9; font-variant-numeric: tabular-nums; }
.otl-yours-move { font-size: var(--ot-text-sm); font-weight: 700; }
.otl-yours-chart { flex: 1 1 calc(9 * var(--ot-text-xs)); min-width: 0; display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 0 var(--ot-space-2); max-width: 360px; margin: 0; color: var(--ot-muted); font-size: var(--ot-text-xs); line-height: 1.2; }
.otl-yours-chart > span { grid-column: 1; text-align: right; }
.otl-yours-chart > span + span { align-self: end; }
.otl-yours-chart > svg { grid-area: 1 / 2 / 3 / 3; display: block; width: 100%; height: auto; }
.otl-yours-chart > figcaption { grid-column: 2; display: flex; justify-content: space-between; margin-top: var(--ot-space-1); }
.otl-yours-facts { flex: 0 0 100%; display: flex; flex-wrap: wrap; gap: var(--ot-space-2) var(--ot-space-5); margin: 0; padding: 0; list-style: none; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-yours-facts strong { display: block; }
.otl-power-heads { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otl-power-heads > p { display: flex; justify-content: flex-end; gap: var(--ot-space-3); margin: 0; text-align: right; }
.otl-power-heads span:last-child { min-width: max(64px, 2.6 * var(--ot-text-xl)); }
.otl-power-heads > p + p { display: none; }
.otl-page .otl-power-row { position: relative; display: grid; grid-template-columns: max(32px, 2.3 * var(--ot-text-xs)) auto minmax(0, 1fr) auto 4.5em max(64px, 2.6 * var(--ot-text-xl)); gap: 2px var(--ot-space-3); align-items: center; }
.otl-power-row .otl-place { width: auto; }
.otl-teams:not([data-led]) > .otl-power-row:first-child .otl-place { color: var(--ot-text); font-size: var(--ot-text-title); }
.otl-teams:not([data-led]) > .otl-power-row:first-child .otl-team-name { font-family: var(--ot-font-head); font-size: var(--ot-text-xl); font-weight: 700; line-height: 1.1; }
.otl-power-row .otl-fig-num { text-align: right; }
.otl-power-open { display: flex; align-items: center; gap: var(--ot-space-1); min-height: 44px; padding: 0; border: 0; background: none; color: inherit; font: inherit; font-weight: 650; line-height: 1.25; text-align: left; white-space: normal; cursor: pointer; }
/* The whole row is the button. */
.otl-power-open::after { content: ""; position: absolute; inset: 0; border-radius: var(--ot-radius-sm); }
.otl-power-open:focus-visible { outline: none; }
.otl-power-open:focus-visible::after { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.otl-power-open > svg { flex: none; color: var(--ot-muted); }
.otl-power-open[aria-expanded="true"] > svg { transform: rotate(90deg); }
.otl-power-move { font-family: var(--ot-font); font-size: var(--ot-text-xs); font-weight: 700; white-space: nowrap; }
.otl-up { color: var(--ot-good); }
.otl-down { color: var(--ot-bad); }
.otl-same { color: var(--ot-muted); }
.otl-power-all { min-width: 3.5em; color: var(--ot-text-2); font-size: var(--ot-text-sm); text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.ots-card .otl-power-blurb { grid-column: 3 / -1; margin: 0 0 var(--ot-space-1); padding-left: var(--ot-space-3); border-left: 2px solid var(--ot-line-strong); color: var(--ot-text-2); font-size: var(--ot-text-base); line-height: 1.35; overflow-wrap: anywhere; }
.otl-power-line { display: block; }
@media (max-width: 699px) {
  /* Two lines: the record under the name, the chart under the points. */
  .otl-page .otl-power-row { grid-template-columns: max(28px, 2.3 * var(--ot-text-xs)) auto minmax(0, 1fr) auto; column-gap: var(--ot-space-2); min-height: 56px; padding-block: 6px; }
  .otl-power-row > * { grid-row: 1; }
  .otl-power-row > .otl-power-line { grid-area: 2 / 4; width: 60px; height: 18px; justify-self: end; }
  .otl-power-row > .otl-power-all { grid-area: 2 / 3; justify-self: start; }
  .otl-power-row > .otl-power-all::after { content: " vs all"; color: var(--ot-muted); }
  .otl-power-row > :is(.otl-place, [data-team], .ots-team) { grid-row: 1 / 3; }
  .otl-power-row > .otl-power-blurb { grid-area: 3 / 3 / auto / -1; }
  /* 44 px to a finger, 19 to the row: the record stands on the rest of it. */
  .otl-power-open { min-height: 0; margin-bottom: -26px; padding-bottom: 26px; }
  .otl-power-heads span:first-child { display: none; }
}
/* Large text: the points beside the record, the name over both. */
@container (max-width: 17em) {
  .otl-page .otl-power-row > .otl-team-name { grid-column: 3 / -1; }
  .otl-page .otl-power-row > .otl-fig-num { grid-area: 2 / 4; }
  .otl-power-row > .otl-power-line { display: none; }
  .otl-power-row > .otl-power-all { min-width: 0; text-align: left; white-space: normal; }
}
@media (min-width: 700px) {
  .otl-power-line { width: 160px; height: 32px; }
}
/* Large text on a wider screen: the name takes the chart's room. */
@media (min-width: 700px) { @container (max-width: 24em) { .otl-power-row > .otl-power-line { width: 0; overflow: hidden; } } }
/* A line of words a team: two columns only where they are wide enough to read. */
@media (max-width: 1199px) { .ots-list2.ots-list2:has(> .otl-power-row) { columns: 1; } }
@media ${WIDE_FROM} {
  .otl-yours { display: grid; grid-template-columns: auto minmax(0, 360px) minmax(0, 1fr); column-gap: var(--ot-space-8); align-items: center; }
  .otl-yours-place > strong { font-size: var(--ot-text-giant); }
  .otl-yours-facts { gap: var(--ot-space-3) var(--ot-space-8); }
  .otl-yours-facts strong { font-size: var(--ot-text-title); }
  .otl-power-heads { columns: calc(1px + var(--ot-large)) 2; column-gap: var(--ot-space-8); }
  .otl-power-heads > p + p { display: flex; max-height: calc(999px - var(--ot-large)); overflow: hidden; }
  .otl-power-line { width: 104px; height: 28px; }
}
`;
