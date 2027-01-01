/** "Nobody took": the panel's Report tab and the Draft page's finished card. */
export const LEFT_CSS = `
.otl-left { display: flex; flex-direction: column; gap: 8px; min-width: 0; }
.otl-left :is(h2, h3) { margin: 0; font-size: var(--ot-text-md); }
.otl-left-pos { display: flex; flex-wrap: wrap; gap: 4px; }
.otl-left-pos button, .otl-left-more { min-height: 40px; min-width: 40px; padding: 4px 10px; border: 1px solid currentColor; border-radius: var(--ot-radius-sm, 6px); background: transparent; color: inherit; font: inherit; cursor: pointer; }
.otl-left-pos button[aria-pressed="true"] { border-width: 2px; font-weight: 700; }
.otl-left ol { list-style: none; margin: 0; padding: 0; }
.otl-left li { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 2px 8px; align-items: center; padding: 6px 0; }
.otl-left li > :first-child { grid-row: span 2; }
.otl-left-name { overflow-wrap: anywhere; font-weight: 600; }
.otl-left-sub { grid-column: 2 / -1; font-size: var(--ot-text-sm); opacity: .85; }
.otl-left-points { font-variant-numeric: tabular-nums; }
.otl-left-note { margin: 0; font-size: var(--ot-text-sm); opacity: .85; }
.otl-left-more { align-self: flex-start; }
`;
