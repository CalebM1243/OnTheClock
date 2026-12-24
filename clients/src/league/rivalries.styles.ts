/** The Rivalries tab's own styles (the rows and cards come from the shared ones). */
export const RIVALRIES_CSS = `
.otv-pickteam { max-width: 360px; margin-bottom: var(--ot-space-4); }
.otv-game { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; gap: 6px; }
.otv-gameside { display: flex; align-items: center; gap: var(--ot-space-2); }
.otv-gameside .otl-team-name { flex: 1 1 0; min-width: 0; }
.otv-gameside + .otv-gameside :is(.otl-team-name, .otl-fig-num) { color: var(--ot-muted); font-weight: 500; }
`;
