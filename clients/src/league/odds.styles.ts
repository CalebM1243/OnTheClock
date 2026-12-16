/** The Playoff odds tab's styles (added after the shared ones). */
export const ODDS_CSS = `
.otl-chart { width: 100%; min-width: 600px; height: auto; margin: 12px 0 4px; background: #0f1318; border: 1px solid #2a323d; border-radius: 12px; }
.otl-grid { stroke: #2a323d; stroke-width: 1; }
.otl-axis { fill: #a7b1bf; font-size: 11px; }
.otl-line path { stroke-linejoin: round; stroke-linecap: round; }
.otl-other path { stroke: #5b6676; stroke-width: 1.5; }
.otl-other .otl-end { fill: #8a95a5; font-size: 11px; }
.otl-mine path { stroke: #ffb224; stroke-width: 3.5; }
.otl-mine circle:not(.otl-swing) { fill: #ffb224; }
.otl-mine .otl-end { fill: #ffb224; font-size: 12px; font-weight: 700; }
.otl-picked path { stroke: #8ab8ff; stroke-width: 3; stroke-dasharray: 8 4; }
.otl-picked rect { fill: #8ab8ff; }
.otl-picked .otl-end { fill: #8ab8ff; font-size: 12px; font-weight: 700; }
.otl-swing { fill: none; stroke: #eef1f5; stroke-width: 2; }
.otl-legend { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0 12px; }
.otl-legend button { min-height: 44px; padding: 0 12px; border-radius: 10px; border: 1px solid #2a323d; background: #0f1318; color: #cfd6df; font: inherit; cursor: pointer; }
.otl-legend button[aria-pressed="true"] { border-color: #8ab8ff; color: #8ab8ff; font-weight: 700; }
.otl-legend button:focus-visible, .otl-details summary:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.otl-sub { margin: 4px 0 8px; font-size: 16px; }
.otl-swings { margin: 0 0 12px; padding-left: 20px; color: #cfd6df; }
.otl-details summary { min-height: 44px; display: flex; align-items: center; cursor: pointer; color: #ffb224; }
.otl-scroll { overflow-x: auto; }
.otl-odds-table th, .otl-odds-table td { white-space: nowrap; }
.otl-odds-table td.num { text-align: right; }
.otl-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
`;
