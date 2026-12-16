/** The scouting page's styles, over the league page's frame, form and tables. */
export const SCOUTING_CSS = `
.osc-links { display: flex; gap: 16px; flex-wrap: wrap; }
.osc-form { grid-template-columns: 1fr auto; }
@media (max-width: 640px) { .osc-form { grid-template-columns: 1fr; } }
.osc-notes { margin: 0; padding-left: 20px; color: #cfd6df; font-size: 14px; }
.osc-notes li + li { margin-top: 4px; }
.osc-grid { list-style: none; margin: 0; padding: 0; display: grid; gap: 14px; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); }
@media (max-width: 640px) { .osc-grid { grid-template-columns: 1fr; } }
.osc-grid > li { display: flex; min-width: 0; }
.osc-mate { display: flex; flex-direction: column; gap: 10px; width: 100%; }
.osc-mate-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
.ots-card .osc-mate-head h2 { margin: 0; font-size: 19px; overflow-wrap: anywhere; }
.osc-slot { flex: none; color: #ffb224; font-weight: 700; font-size: 14px; font-variant-numeric: tabular-nums; }
.ots-card .osc-confidence { margin: 0; font-size: 13px; font-weight: 600; letter-spacing: .02em; }
.osc-none { color: #a7b1bf; }
.osc-low { color: #ffd27a; }
.osc-medium, .osc-high { color: #8fd19e; }
.osc-habits { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 6px; font-size: 15px; color: #eef1f5; }
.ots-card .osc-quiet { margin: 0; color: #a7b1bf; font-size: 13px; }
.osc-tag { display: inline-block; padding: 1px 8px; margin-right: 4px; border-radius: 999px; border: 1px solid #3a4452; color: #cfd6df; font-size: 12px; font-weight: 600; }
.osc-early { font-size: 14px; }
.osc-early caption { text-align: left; color: #cfd6df; font-weight: 600; padding-bottom: 4px; }
.osc-early th[scope="row"] { white-space: nowrap; color: #ffb224; font-variant-numeric: tabular-nums; vertical-align: top; }
.osc-early th:nth-child(2) { text-align: left; }
`;
