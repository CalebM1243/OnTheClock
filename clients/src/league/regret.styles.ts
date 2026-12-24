/** The Lineup regret tab's own styles (after the league page's shared ones). */
export const REGRET_CSS = `
.otb-lead { font-size: var(--ot-text-base); }
.otb-board { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otb-row { display: grid; grid-template-columns: minmax(80px, 150px) 1fr auto; gap: 2px var(--ot-space-3); align-items: center; }
.otb-name { font-weight: 600; overflow-wrap: anywhere; }
.otb-bar { height: 12px; border-radius: var(--ot-radius-sm); background: var(--ot-inset); border: 1px solid var(--ot-line); overflow: hidden; }
.otb-fill { display: block; height: 100%; background: var(--ot-accent-mark); border-radius: var(--ot-radius-sm); }
.otb-num { font-variant-numeric: tabular-nums; font-weight: 700; color: var(--ot-text); text-align: right; }
.otb-sub { grid-column: 1 / -1; color: var(--ot-muted); font-size: var(--ot-text-sm); }
@media (max-width: 520px) { .otb-row { grid-template-columns: 1fr auto; } .otb-bar { grid-column: 1 / -1; grid-row: 2; } .otb-sub { grid-row: 3; } }
.otb-scroll { overflow-x: auto; border-radius: var(--ot-radius-sm); }
.otb-scroll:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.ots-frame .otb-grid { display: table; width: auto; border-collapse: separate; border-spacing: 3px; font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.ots-frame .otb-grid th { font-weight: 600; color: var(--ot-muted); padding: 2px 4px; text-align: center; white-space: nowrap; border: 0; text-transform: none; letter-spacing: 0; }
.ots-frame .otb-grid th[scope="row"] { text-align: left; color: var(--ot-text); padding-right: var(--ot-space-3); }
.ots-frame .otb-grid td { padding: 0; border: 0; vertical-align: middle; }
.otb-cell { min-width: 30px; height: 28px; text-align: center; border-radius: var(--ot-radius-sm); color: var(--ot-text); }
.otb-empty { background: var(--ot-inset); border-radius: var(--ot-radius-sm); }
.otb-lost { outline: 2px solid var(--ot-text); outline-offset: -2px; }
`;
