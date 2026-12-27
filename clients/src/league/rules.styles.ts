/** The "League rules" page's own styles (league/LeagueRules.tsx). */
export const LEAGUE_RULES_CSS = `
.otl-rules h2 { margin: 0; font-size: var(--ot-text-lg); line-height: 1.4; }
.otl-rules-odd { margin: var(--ot-space-2) 0; padding-left: 1.2em; line-height: 1.5; }
.otl-rules-table { width: 100%; border-collapse: collapse; line-height: 1.5; }
.otl-rules-table th, .otl-rules-table td { padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); vertical-align: top; overflow-wrap: anywhere; }
.otl-rules-table tr:first-child > * { border-top: 0; }
.otl-rules-table th { padding-right: var(--ot-space-3); color: var(--ot-muted); font-weight: 400; text-align: left; }
.otl-rules-table td { font-weight: 600; text-align: right; }
.otl-rules-group summary { display: flex; align-items: center; min-height: 44px; cursor: pointer; }
.otl-rules-go { display: inline-flex; align-items: center; min-height: 44px; font-size: var(--ot-text-sm); font-weight: 600; }
`;
