/** The Rivalries tab's own styles (the rows and cards come from the shared ones). */
export const RIVALRIES_CSS = `
/* Nobody picked yet: the two game lists sit side by side, not alone in the second column. */
@media (min-width: 900px) { [data-unpicked] > .otl-col { grid-column: 1 / -1; display: grid; grid-template-columns: 1fr 1fr; gap: var(--ot-space-4); } [data-unpicked] > [aria-labelledby="otv-all-title"] { display: none; } }
.otv-pickteam { max-width: 360px; margin-bottom: var(--ot-space-4); }
.otv-game { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; gap: 6px; }
.otv-gameside { display: flex; align-items: center; gap: var(--ot-space-2); }
.otv-gameside .otl-team-name { flex: 1 1 0; min-width: 0; }
.otv-gameside + .otv-gameside :is(.otl-team-name, .otl-fig-num) { color: var(--ot-muted); font-weight: 500; }
`;
