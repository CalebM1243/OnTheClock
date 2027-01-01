/** Who's left (WhosLeft.tsx). */
export const WHO_CSS = `
.otl-who { display: flex; flex-direction: column; gap: var(--ot-space-2); max-width: 640px; }
.otl-who h2, .otl-who .otl-group, .otl-who p { margin: 0; }
.ots-card .otl-who-list { list-style: none; margin: 0; padding: 0; }
.otl-who-list li { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 44px; border-bottom: 1px solid var(--ot-line); }
.otl-who-list li:last-child { border-bottom: 0; }
.otl-who-list li[data-mine] .otl-who-name { font-weight: 700; }
.otl-who-name { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.otl-who-list[data-out] .otl-who-name { color: var(--ot-muted); }
.otl-who-you { color: var(--ot-muted); font-weight: 400; }
`;
