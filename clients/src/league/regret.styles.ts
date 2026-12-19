/** The Lineup regret tab's own styles (after the league page's shared ones). */
export const REGRET_CSS = `
.otb-lead { font-size: 16px; }
.otb-board { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 12px; }
.otb-row { display: grid; grid-template-columns: minmax(80px, 150px) 1fr auto; gap: 2px 12px; align-items: center; }
.otb-name { font-weight: 600; overflow-wrap: anywhere; }
.otb-bar { height: 14px; border-radius: 7px; background: #0f1318; border: 1px solid #2a323d; overflow: hidden; }
.otb-fill { display: block; height: 100%; background: #d68c1a; border-radius: 7px; }
.otb-num { font-variant-numeric: tabular-nums; font-weight: 700; color: #ffb224; text-align: right; }
.otb-sub { grid-column: 1 / -1; color: #a7b1bf; font-size: 13px; }
@media (max-width: 520px) { .otb-row { grid-template-columns: 1fr auto; } .otb-bar { grid-column: 1 / -1; grid-row: 2; } .otb-sub { grid-row: 3; } }
.otb-scroll { overflow-x: auto; border-radius: 6px; }
.otb-scroll:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.otb-grid { display: table; width: auto; border-collapse: separate; border-spacing: 3px; font-size: 12px; font-variant-numeric: tabular-nums; }
.otb-grid th { font-weight: 600; color: #a7b1bf; padding: 2px 4px; text-align: center; white-space: nowrap; }
.otb-grid th[scope="row"] { text-align: left; color: #eef1f5; padding-right: 10px; }
.otb-cell { min-width: 30px; height: 28px; text-align: center; border-radius: 5px; color: #fff; }
.otb-empty { background: #0f1318; border-radius: 5px; }
.otb-lost { outline: 2px solid #fff; outline-offset: -2px; }
`;
