/** The "All-league team" page's rows (league/AllLeague.tsx). */
export const ALL_LEAGUE_CSS = `
.ota-pair { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-4); }
@media (min-width: 900px) { .ota-pair { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-6); align-items: start; } }
.ota li { display: flex; align-items: center; gap: var(--ot-space-3); }
.ota li .otl-team-words { flex: 1; min-width: 0; }
.ota li[data-mine] { box-shadow: inset 3px 0 0 var(--ot-accent-mark); }
.ota-by { display: flex; align-items: center; gap: var(--ot-space-1); }
.ota-figure { display: flex; flex-direction: column; align-items: flex-end; font-variant-numeric: tabular-nums; }
.ota-figure strong { font-family: var(--ot-font-head); font-size: var(--ot-text-title); }
.ota-second .ota-figure strong { font-size: var(--ot-text-lg); }
`;
