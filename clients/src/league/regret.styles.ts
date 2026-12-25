/** The Lineup regret tab's own styles (after the league page's shared ones). */
export const REGRET_CSS = `
.ots-card .otb-lead { margin: var(--ot-space-3) 0 0; color: var(--ot-text-2); }
.otb-cost { color: var(--ot-bad); }
.otb-who { font-size: var(--ot-text-sm); color: var(--ot-text-2); overflow-wrap: anywhere; }
/* Room at the edge for the ring round your own team's circle. */
.otb-scroll { overflow-x: auto; margin: 0 -4px; padding: 0 4px; border-radius: var(--ot-radius-sm); }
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
`;
