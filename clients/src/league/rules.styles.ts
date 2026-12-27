/** The "League rules" page's own styles (league/LeagueRules.tsx). */
export const LEAGUE_RULES_CSS = `
.otl-rules { display: grid; grid-template-columns: minmax(0, 1fr); align-items: start; gap: var(--ot-space-3); }
.otl-rules > .ots-card { margin: 0; }
@media (min-width: 800px) { .otl-rules { grid-template-columns: repeat(2, minmax(0, 1fr)); } .otl-rules > :first-child { grid-column: 1 / -1; } }
.otl-rules h2 { margin: 0; font-size: var(--ot-text-lg); line-height: 1.4; }
.otl-rules-odd { margin: var(--ot-space-2) 0; padding-left: 1.2em; line-height: 1.5; }
/* The frame makes tables scroll sideways: this one wraps instead. */
.ots-card table.otl-rules-table { display: table; width: 100%; table-layout: fixed; border-collapse: collapse; line-height: 1.5; }
.ots-card .otl-rules-table th, .ots-card .otl-rules-table td { white-space: normal; padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); border-bottom: 0; vertical-align: top; overflow-wrap: anywhere; }
.ots-card .otl-rules-table tr:first-child > * { border-top: 0; }
.ots-card .otl-rules-table th { padding-right: var(--ot-space-3); color: var(--ot-muted); font-weight: 400; text-align: left; }
.ots-card .otl-rules-table td { font-weight: 600; text-align: right; }
.otl-rules-group summary { display: flex; align-items: center; min-height: 44px; cursor: pointer; }
.otl-rules-go { display: inline-flex; align-items: center; min-height: 44px; font-size: var(--ot-text-sm); font-weight: 600; }
`;
