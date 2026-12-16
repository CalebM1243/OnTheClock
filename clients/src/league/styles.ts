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
.otl-profiles { list-style: none; margin: 0; padding: 0; display: grid; gap: 14px; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); }
.otl-profile h2 { margin: 0 0 8px; font-size: 18px; }
.otl-badges { display: flex; flex-wrap: wrap; gap: 6px; margin: 0 0 10px; min-height: 0; }
.otl-badges:empty { display: none; }
.otl-badge { padding: 4px 10px; border-radius: 999px; background: #2a2110; border: 1px solid #5c4512; color: #ffd27a; font-size: 13px; font-weight: 600; }
.otl-stats { display: grid; grid-template-columns: auto 1fr; gap: 6px 14px; margin: 0; font-size: 14px; }
.otl-stats dt { color: #a7b1bf; }
.otl-stats dd { margin: 0; color: #eef1f5; }
.otl-hurt { color: #ff8a7a; font-weight: 600; }
.ots-card .otl-note { color: #a7b1bf; font-size: 13px; margin: 12px 0 0; }
.otl-platforms { display: inline-flex; gap: 6px; padding: 4px; border-radius: 12px; background: #0f1318; border: 1px solid #2a323d; align-self: flex-start; }
.otl-platforms button { min-height: 44px; min-width: 88px; padding: 0 16px; border-radius: 9px; border: 0; background: transparent; color: #cfd6df; font: inherit; cursor: pointer; }
.otl-platforms button[aria-pressed="true"] { background: #ffb224; color: #1a1408; font-weight: 700; }
.otl-pick { display: flex; flex-direction: column; gap: 4px; font-size: 14px; color: #cfd6df; }
.otl-pick select { min-height: 44px; padding: 0 12px; border-radius: 10px; border: 1px solid #2a323d; background: #0f1318; color: #eef1f5; font: inherit; }
.otl-trade-cols { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
@media (max-width: 640px) { .otl-trade-cols { grid-template-columns: 1fr; } }
.otl-trade-team { margin: 0; padding: 12px; border: 1px solid #2a323d; border-radius: 12px; background: #0f1318; min-width: 0; }
.otl-trade-team legend { padding: 0 6px; font-weight: 700; color: #eef1f5; }
.otl-trade-players { list-style: none; margin: 10px 0 0; padding: 0; max-height: 420px; overflow-y: auto; }
.otl-trade-players label { display: grid; grid-template-columns: auto 1fr auto; gap: 10px; align-items: center; min-height: 44px; padding: 4px 6px; border-radius: 8px; cursor: pointer; }
.otl-trade-players label:hover { background: #161c23; }
.otl-trade-players input { width: 20px; height: 20px; accent-color: #ffb224; }
.otl-trade-players input:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.otl-trade-name { display: flex; flex-wrap: wrap; gap: 2px 8px; align-items: baseline; }
.otl-trade-meta { color: #a7b1bf; font-size: 13px; font-weight: 400; }
.otl-trade-pts { font-variant-numeric: tabular-nums; color: #cfd6df; }
.otl-analyze { margin-top: 14px; min-height: 44px; padding: 0 20px; border-radius: 10px; border: 0; background: #ffb224; color: #1a1408; font: inherit; font-weight: 700; cursor: pointer; }
.otl-analyze:disabled { background: #3a3220; color: #8a7a55; cursor: not-allowed; }
.otl-analyze:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.otl-trade-side { padding: 14px; border-radius: 12px; background: #0f1318; border: 1px solid #2a323d; }
.otl-trade-side h3 { margin: 0 0 8px; font-size: 17px; }
.ots-card .otl-trade-side p { margin: 0 0 8px; }
.ots-card .otl-trade-delta { font-size: 26px; font-weight: 800; font-variant-numeric: tabular-nums; }
.otl-up { color: #5fd38d; }
.otl-down { color: #ff8a7a; }
.otl-trade-odds { display: grid; grid-template-columns: auto 1fr; gap: 4px 12px; margin: 0 0 8px; font-variant-numeric: tabular-nums; }
.otl-trade-odds dt { color: #a7b1bf; }
.otl-trade-odds dd { margin: 0; }
.otr-recap h2 { font-size: 24px; margin: 0 0 14px; }
.otr-grid { list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); }
.otr-award { display: flex; flex-direction: column; gap: 6px; padding: 16px; border-radius: 16px; border: 1px solid var(--tone-line); background: linear-gradient(145deg, var(--tone-bg), #0f1318 75%); }
.otr-title { color: var(--tone); font-size: 13px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; }
.otr-winner { font-size: 24px; line-height: 1.15; color: #fff; }
.otr-stat { font-size: 18px; font-weight: 700; color: var(--tone); font-variant-numeric: tabular-nums; }
.otr-detail { color: #cfd6df; font-size: 14px; }
.otr-gold { --tone: #ffb224; --tone-bg: #3a2a08; --tone-line: #6b4d10; }
.otr-red { --tone: #ff7a6b; --tone-bg: #3a1411; --tone-line: #6b2a24; }
.otr-green { --tone: #5fdc8f; --tone-bg: #0f3320; --tone-line: #1f6b40; }
.otr-blue { --tone: #7ab8ff; --tone-bg: #0f2540; --tone-line: #24497a; }
.otr-violet { --tone: #c49bff; --tone-bg: #2a1745; --tone-line: #523384; }
.otr-share { display: flex; align-items: center; gap: 12px; margin-top: 14px; color: #a7b1bf; font-size: 14px; }
`;
