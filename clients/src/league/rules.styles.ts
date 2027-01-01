/** The "League rules" page's own styles (league/LeagueRules.tsx). */
export const LEAGUE_RULES_CSS = `
.otl-rules { display: grid; grid-template-columns: minmax(0, 1fr); align-items: start; gap: var(--ot-space-3); }
.otl-rules > .ots-card { margin: 0; }
/* Two columns that each pack their own cards: in a grid, a short card left a hole beside a long one. */
@media (min-width: 800px) { .otl-rules { display: block; columns: 2; column-gap: var(--ot-space-3); } .otl-rules > * { break-inside: avoid; } .otl-rules > .ots-card { margin-bottom: var(--ot-space-3); } .otl-rules > :first-child, .otl-rules > .otl-dates + * { column-span: all; } }
.otl-rules h2 { margin: 0; font-size: var(--ot-text-lg); line-height: 1.4; }
.otl-rules-odd { margin: var(--ot-space-2) 0; padding-left: 1.2em; line-height: 1.5; }
/* The frame makes tables scroll sideways: this one wraps instead. */
.ots-card table.otl-rules-table { display: table; width: 100%; table-layout: fixed; border-collapse: collapse; line-height: 1.5; }
.ots-card .otl-rules-table th, .ots-card .otl-rules-table td { white-space: normal; padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); border-bottom: 0; vertical-align: top; overflow-wrap: anywhere; }
.ots-card .otl-rules-table tr:first-child > * { border-top: 0; }
.ots-card .otl-rules-table th { padding-right: var(--ot-space-3); color: var(--ot-muted); font-weight: 400; text-align: left; }
.ots-card .otl-rules-table td { font-weight: 600; text-align: right; }
.otl-rules-group summary { display: flex; align-items: center; min-height: 44px; cursor: pointer; }
.otl-dates ul { list-style: none; margin: var(--ot-space-2) 0 0; padding: 0; line-height: 1.5; }
.otl-dates li { display: flex; flex-wrap: wrap; align-items: baseline; column-gap: var(--ot-space-2); padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); }
.otl-dates li:first-child { border-top: 0; }
.otl-dates li b { flex: 1 1 11em; font-weight: 600; }
.otl-date-past, .otl-date-past b { color: var(--ot-muted); font-weight: 400; }
.otl-date-far { font-weight: 600; }
.otl-rules-go { display: inline-flex; align-items: center; min-height: 44px; font-size: var(--ot-text-sm); font-weight: 600; }
`;
