/** The Trade analyzer tab's own styles (after the league page's shared ones). */
export const ANALYZER_CSS = `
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
`;
