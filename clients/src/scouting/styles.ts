/** The scouting page's styles, over the league page's frame, form and tables. */
export const SCOUTING_CSS = `
.osc-form { grid-template-columns: 1fr auto; }
@media (max-width: 640px) { .osc-form { grid-template-columns: 1fr; } }
.osc-notes { margin: 0; padding-left: 20px; color: var(--ot-text-2); font-size: 14px; }
.osc-notes li + li { margin-top: 4px; }
.osc-grid { list-style: none; margin: 0; padding: 0; display: grid; gap: 14px; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); }
@media (max-width: 640px) { .osc-grid { grid-template-columns: 1fr; } }
.osc-grid > li { display: flex; min-width: 0; }
.osc-mate { display: flex; flex-direction: column; gap: 10px; width: 100%; }
.osc-mate-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
.ots-card .osc-mate-head h2 { margin: 0; font-size: 19px; overflow-wrap: anywhere; }
.osc-slot { flex: none; color: var(--ot-accent); font-weight: 700; font-size: 14px; font-variant-numeric: tabular-nums; }
.ots-card .osc-confidence { margin: 0; font-size: 13px; font-weight: 600; letter-spacing: .02em; }
.osc-none { color: var(--ot-muted); }
.osc-low { color: var(--ot-accent-text); }
.osc-medium, .osc-high { color: var(--ot-good); }
.osc-habits { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 6px; font-size: 15px; color: var(--ot-text); }
.ots-card .osc-quiet { margin: 0; color: var(--ot-muted); font-size: 13px; }
.osc-tag { display: inline-block; padding: 1px 8px; margin-right: 4px; border-radius: 999px; border: 1px solid var(--ot-line-strong); color: var(--ot-text-2); font-size: 12px; font-weight: 600; }
.osc-early { font-size: 14px; }
.osc-early caption { text-align: left; color: var(--ot-text-2); font-weight: 600; padding-bottom: 4px; }
.osc-early th[scope="row"] { white-space: nowrap; color: var(--ot-accent); font-variant-numeric: tabular-nums; vertical-align: top; }
.osc-early th:nth-child(2) { text-align: left; }
`;
