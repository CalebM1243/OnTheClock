/** The Lineup regret tab's own styles (after the league page's shared ones). */
export const REGRET_CSS = `
.ots-card .otb-lead { margin: var(--ot-space-3) 0 0; color: var(--ot-text-2); }
.otb-cost { margin-left: var(--ot-space-2); padding: 1px 6px; border-radius: var(--ot-radius-sm); background: var(--ot-bad-bg); color: var(--ot-bad); font-size: var(--ot-text-xs); font-weight: 600; white-space: nowrap; }
.ots-card .otb-yours { list-style: none; margin: 0 0 var(--ot-space-3); padding: 0; color: var(--ot-text-2); }
.otb-yours > li { padding: var(--ot-space-2) 0; }
.otl-teams > .otb-week { display: block; }
.otb-head { display: flex; align-items: center; gap: var(--ot-space-3); min-width: 0; }
.otb-swap { display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); align-items: start; gap: var(--ot-space-2); margin-top: var(--ot-space-3); }
.otb-side { min-width: 0; }
.otb-arrow { display: flex; margin-top: 38px; color: var(--ot-muted); }
.otb-faces { list-style: none; margin: var(--ot-space-1) 0 0; padding: 0; display: grid; grid-template-columns: 1fr 1fr; gap: var(--ot-space-1); }
.otb-faces > li { display: flex; flex-direction: column; min-width: 0; padding: var(--ot-space-1) 0; }
.otb-faces .op-lead { margin: 0 0 6px; }
.otb-faces .ot-tap { align-self: flex-start; }
.otb-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: var(--ot-text-sm); font-weight: 600; line-height: 1.3; }
.otb-points { color: var(--ot-muted); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otb-faces > .otb-nobody { justify-content: center; min-height: 48px; color: var(--ot-muted); font-size: var(--ot-text-sm); }
/* Room at the edge for the ring round your own team's circle. */
.otb-scroll { position: relative; overflow-x: auto; margin: 0 -4px; padding: 0 4px; border-radius: var(--ot-radius-sm); }
.otb-scroll:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.ots-frame .otb-grid { display: table; width: 100%; border-collapse: separate; border-spacing: 2px; font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.ots-frame .otb-grid th { font-weight: 600; color: var(--ot-muted); padding: 0; text-align: center; white-space: nowrap; border: 0; text-transform: none; letter-spacing: 0; }
.ots-frame .otb-grid th[scope="col"]:first-child { text-align: left; }
.ots-frame .otb-grid th[scope="row"] { position: sticky; left: 0; background: var(--ot-surface); text-align: left; color: var(--ot-text); padding-right: var(--ot-space-3); }
.ots-frame .otb-grid td { padding: 0; border: 0; vertical-align: middle; }
.otb-cell { min-width: 19px; height: 32px; text-align: center; border-radius: var(--ot-radius-sm); color: var(--ot-text); }
/* On a phone the disc alone names the row (the name stays for screen readers), so a whole
   season fits the width. */
@media (max-width: 700px) {
  .ots-frame .otb-grid { border-spacing: 1px 3px; }
  .ots-frame .otb-grid th[scope="row"] { padding-right: 3px; }
  .otb-team-head { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  .otb-team { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
}
.otb-empty { background: var(--ot-inset); border-radius: var(--ot-radius-sm); }
.otb-lost { outline: 2px solid var(--ot-text); outline-offset: -2px; }
/* One column: a costly week's players beside their words, not over them. */
@media (max-width: 899.98px) {
  .otb-swap { margin-top: var(--ot-space-1); }
  .otb-arrow { margin-top: 32px; }
  .otb-faces { grid-template-columns: 1fr; gap: 0; margin: 0; }
  .otb-faces > li { display: grid; grid-template-columns: auto minmax(0, 1fr); column-gap: var(--ot-space-2); padding: 2px 0; }
  .otb-faces > li > :first-child { grid-row: 1 / span 2; align-self: center; }
  .otb-faces .op-lead { margin: 0; }
  .otb-name { align-self: end; }
  .otb-faces > .otb-nobody { display: flex; }
}
`;
