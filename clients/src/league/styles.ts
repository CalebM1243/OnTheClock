/** The waiver page's styles, over the stats page's frame and cards. */
export const LEAGUE_CSS = `
#app { height: auto; display: block; }
.ots-frame { display: flex; flex-direction: column; gap: 16px; }
.ots-header { margin-bottom: 0; }
.otb-links { display: flex; gap: 16px; }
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
.otl-table th:not(:first-child), .otl-table td.num { text-align: right; font-variant-numeric: tabular-nums; }
@media (max-width: 480px) {
  .otl-table { font-size: 13px; }
  .otl-table th, .otl-table td { padding: 6px 4px; overflow-wrap: anywhere; }
  .otl-table td.num { overflow-wrap: normal; white-space: nowrap; }
}
.otl-hurt { color: #ff8a7a; font-weight: 600; }
.ots-card .otl-note { color: #a7b1bf; font-size: 13px; margin: 12px 0 0; }
.otl-platforms { display: inline-flex; flex-wrap: wrap; max-width: 100%; box-sizing: border-box; gap: 6px; padding: 4px; border-radius: 12px; background: #0f1318; border: 1px solid #2a323d; align-self: flex-start; }
.otl-platforms button { min-height: 44px; min-width: 88px; padding: 0 16px; border-radius: 9px; border: 0; background: transparent; color: #cfd6df; font: inherit; cursor: pointer; }
.otl-platforms button[aria-pressed="true"] { background: #ffb224; color: #1a1408; font-weight: 700; }
.otl-pick { display: flex; flex-direction: column; gap: 4px; font-size: 14px; color: #cfd6df; }
.otl-pick select { min-height: 44px; padding: 0 12px; border-radius: 10px; border: 1px solid #2a323d; background: #0f1318; color: #eef1f5; font: inherit; }
/* One look for every tab: flat cards, hairline rows instead of boxed lists, quiet tables. */
.ots-card { border-radius: 8px; border-color: #232b36; }
.ots-card h2 { font-size: 17px; font-weight: 700; letter-spacing: -0.01em; }
.otl-moves { gap: 0; }
.otl-move { padding: 12px 6px; margin: 0 -6px; border-radius: 4px; background: transparent; border: 0; border-top: 1px solid #232b36; }
.otl-move:first-child { border-top: 0; }
.otl-move:hover { background: #161d26; }
.otl-move strong { font-size: 15px; font-weight: 600; }
.otl-gain { font-size: 15px; }
.otl-table { font-size: 14px; }
.otl-table th { font-size: 11px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: #8a95a5; border-bottom-color: #3a4452; white-space: nowrap; }
.otl-table td { border-bottom-color: #1c232c; }
@media (max-width: 480px) { .otl-table th { white-space: normal; letter-spacing: 0.04em; } }
.otl-table tbody tr:hover { background: #161d26; }
.otl-form input, .otl-pick select { border-radius: 6px; }
.otl-form button, .otl-refresh { border-radius: 6px; }
.otl-platforms { border-radius: 8px; }
.otl-platforms button { border-radius: 6px; }
`;
