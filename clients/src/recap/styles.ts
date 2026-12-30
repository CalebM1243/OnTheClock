export const RECAP_CSS = `
/* Names are typed by other people, and one long word must not widen the page. */
.ots-page { grid-template-columns: minmax(0, 1fr); }
.ots-page .ots-card { min-width: 0; overflow-wrap: anywhere; }
.otx-score b { flex: none; white-space: nowrap; }
.otx-games, .otx-table { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 12px; }
.otx-games h3, .otx-games p { margin: 0 0 4px; overflow-wrap: anywhere; }
.otx-score { max-width: none; display: flex; justify-content: space-between; gap: 12px; }
.otx-score span { min-width: 0; }
.otx-table li { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; }
.otx-name { flex: 1 1 10em; min-width: 0; overflow-wrap: anywhere; }
.otx-place { min-width: 1.5em; }
.otx-tag { font-weight: 700; }
.otx-made { color: var(--ot-muted); }
`;
