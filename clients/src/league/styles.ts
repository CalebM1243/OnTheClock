/** The waiver page's styles, over the stats page's frame and cards. */
export const LEAGUE_CSS = `
#app { height: auto; display: block; }
.ots-frame { display: flex; flex-direction: column; gap: 16px; }
.ots-header { margin-bottom: 0; }
.ots-card h2 { margin: 0 0 12px; font-size: 20px; line-height: 1.25; }
.ots-card p { margin: 0 0 12px; }
.otl-form { display: grid; gap: 10px; grid-template-columns: 1fr 1fr auto; align-items: end; }
@media (max-width: 640px) { .otl-form { grid-template-columns: 1fr; } }
.otl-form label { display: flex; flex-direction: column; gap: 4px; font-size: 14px; color: #cfd6df; }
.otl-form input { min-height: 44px; padding: 0 12px; border-radius: 10px; border: 1px solid #2a323d; background: #0f1318; color: #eef1f5; font: inherit; }
.otl-form button, .otl-refresh { min-height: 44px; padding: 0 16px; border-radius: 10px; border: 0; background: #ffb224; color: #1a1408; font-weight: 700; font: inherit; cursor: pointer; }
.otl-age { color: #a7b1bf; font-size: 14px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; }
.otl-age .otl-refresh { margin-left: auto; min-height: 40px; background: transparent; color: #ffb224; border: 1px solid #5c4512; font-weight: 600; }
.otl-age .otl-refresh:hover { background: #2a2110; }
.otl-form button:focus-visible, .otl-refresh:focus-visible, .otl-platforms button:focus-visible, .otl-form input:focus-visible, .otl-pick select:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.otl-moves { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.otl-move { display: grid; grid-template-columns: 1fr auto; gap: 4px 12px; padding: 12px 14px; border-radius: 12px; background: #0f1318; border: 1px solid #2a323d; }
.otl-move strong { font-size: 16px; }
.otl-gain { color: #ffb224; font-weight: 700; font-variant-numeric: tabular-nums; text-align: right; }
.otl-why { color: #a7b1bf; font-size: 14px; grid-column: 1 / -1; }
.otl-news { color: #a7b1bf; font-size: 13px; grid-column: 1 / -1; }
.ots-card .otl-window { color: #ffd27a; font-size: 14px; margin: -4px 0 12px; }
.otl-table { display: table; width: 100%; margin: 0; border-collapse: collapse; font-size: 15px; }
.otl-table th, .otl-table td { text-align: left; padding: 8px 8px; border-bottom: 1px solid #2a323d; white-space: normal; }
.otl-table th:first-child, .otl-table td:first-child { padding-left: 0; }
.otl-table th:nth-child(3), .otl-table td.num { text-align: right; font-variant-numeric: tabular-nums; }
.otl-hurt { color: #ff8a7a; font-weight: 600; }
.ots-card .otl-note { color: #a7b1bf; font-size: 13px; margin: 12px 0 0; }
.otl-platforms { display: inline-flex; gap: 6px; padding: 4px; border-radius: 12px; background: #0f1318; border: 1px solid #2a323d; align-self: flex-start; }
.otl-platforms button { min-height: 44px; min-width: 88px; padding: 0 16px; border-radius: 9px; border: 0; background: transparent; color: #cfd6df; font: inherit; cursor: pointer; }
.otl-platforms button[aria-pressed="true"] { background: #ffb224; color: #1a1408; font-weight: 700; }
.otl-pick { display: flex; flex-direction: column; gap: 4px; font-size: 14px; color: #cfd6df; }
.otl-pick select { min-height: 44px; padding: 0 12px; border-radius: 10px; border: 1px solid #2a323d; background: #0f1318; color: #eef1f5; font: inherit; }
.otr-lead { font-size: 16px; }
.otr-board { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 12px; }
.otr-row { display: grid; grid-template-columns: minmax(80px, 150px) 1fr auto; gap: 2px 12px; align-items: center; }
.otr-name { font-weight: 600; overflow-wrap: anywhere; }
.otr-bar { height: 14px; border-radius: 7px; background: #0f1318; border: 1px solid #2a323d; overflow: hidden; }
.otr-fill { display: block; height: 100%; background: #d68c1a; border-radius: 7px; }
.otr-num { font-variant-numeric: tabular-nums; font-weight: 700; color: #ffb224; text-align: right; }
.otr-sub { grid-column: 1 / -1; color: #a7b1bf; font-size: 13px; }
@media (max-width: 520px) { .otr-row { grid-template-columns: 1fr auto; } .otr-bar { grid-column: 1 / -1; grid-row: 2; } .otr-sub { grid-row: 3; } }
.otr-scroll { overflow-x: auto; }
.otr-grid { border-collapse: separate; border-spacing: 3px; font-size: 12px; font-variant-numeric: tabular-nums; }
.otr-grid th { font-weight: 600; color: #a7b1bf; padding: 2px 4px; text-align: center; white-space: nowrap; }
.otr-grid th[scope="row"] { text-align: left; color: #eef1f5; padding-right: 10px; }
.otr-cell { min-width: 30px; height: 28px; text-align: center; border-radius: 5px; color: #fff; }
.otr-empty { background: #0f1318; border-radius: 5px; }
.otr-lost { outline: 2px solid #fff; outline-offset: -2px; }
`;
