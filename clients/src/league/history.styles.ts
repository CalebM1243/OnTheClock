/** League history's own styles (the rows and cards come from the shared ones). */
export const HISTORY_CSS = `
/* Champions, the table, then the sentences; side by side the table stands on the right. */
@media (min-width: 900px) {
  .otl-page.otlh[data-cols] { grid-template-rows: auto 1fr; }
  .otlh > [aria-labelledby="otlh-all"] { grid-column: 2; grid-row: 1 / span 2; }
  .otlh > [aria-labelledby="otlh-marks"] { grid-column: 1; }
}
.otlh [aria-labelledby="otlh-champions"] .ots-icon { color: var(--ot-accent-text); }
.otlh-year { font-variant-numeric: tabular-nums; font-weight: 700; min-width: 2.8em; flex: none; }
/* A long or rude team name takes two lines at most. */
.otlh .otl-team-name { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; }
.otlh [data-mine] .otl-team-name { color: var(--ot-accent-text); }
.otlh-marks { margin: 0; display: grid; gap: var(--ot-space-3); }
.otlh-marks dt { color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; }
.otlh-marks dd { margin: 0; overflow-wrap: anywhere; }
@media (min-width: 900px) { .otlh > .ot-btn { justify-self: start; align-self: start; } }
`;
