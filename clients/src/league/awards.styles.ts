/** The awards shelf's own styles. */
export const AWARDS_CSS = `
.otla-badges { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); list-style: none; margin: var(--ot-space-3) 0 0; padding: 0; }
.otla-badges li { min-width: 0; max-width: 100%; }
.otla-badge { min-height: var(--ot-control); max-width: 100%; text-align: left; white-space: normal; }
.otla-badge b { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-variant-numeric: tabular-nums; }
.otla-weeks { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); margin: var(--ot-space-2) 0 0; }
.otla-weeks a { display: inline-flex; align-items: center; justify-content: center; min-width: var(--ot-control); min-height: var(--ot-control); }
.otla-name { margin: 0; overflow-wrap: anywhere; }
@media (min-width: 900px) { .otl-page.otla[data-cols] > .otla-wide { grid-column: 1 / -1; } }
`;
