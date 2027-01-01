export const STRENGTHS_CSS = `
.otl-str-wait { min-height: 340px; }
.otl-str-who { display: flex; align-items: center; gap: var(--ot-space-2); }
.otl-str-who .otl-str-pick { flex: 1; min-width: 0; }
.otl-str-pick { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-str-pick select { flex: 1 1 12em; min-width: 0; max-width: 24em; }
.ots-card .otl-str-said { margin: var(--ot-space-2) 0 0; font-weight: 650; }
.otl-str-rows { list-style: none; margin: 0; padding: 0; max-width: 640px; }
/* A laptop's card is wide: two positions side by side, not six short lines down its left half. */
@media (min-width: 900px) { .otl-str-rows { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--ot-space-6); max-width: none; } .otl-str-rows > li:nth-child(2) { border-top: 0; } }
.otl-str-rows > li { display: flex; flex-wrap: wrap; gap: var(--ot-space-1) var(--ot-space-3); align-items: baseline; padding: var(--ot-space-2) 0; }
.otl-str-rows > li + li { border-top: 1px solid var(--ot-line); }
.otl-str-rows strong { min-width: 3em; }
.otl-str-pts { font-variant-numeric: tabular-nums; }
.otl-str-place { margin-left: auto; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-str-bar { position: relative; flex: 0 0 100%; height: 8px; border-radius: var(--ot-radius-sm); background: var(--ot-inset); box-shadow: inset 0 0 0 1px var(--ot-line); }
.otl-str-bar > i { position: absolute; inset: 0 auto 0 0; min-width: 4px; border-radius: var(--ot-radius-sm); background: var(--ot-meter); }
.otl-str-bar > b { position: absolute; top: -3px; bottom: -3px; width: 2px; margin-left: -1px; background: var(--ot-text); }
.otl-str-go { display: inline-flex; align-items: center; align-self: flex-start; gap: var(--ot-space-1); min-height: var(--ot-control); font-size: var(--ot-text-sm); font-weight: 600; text-decoration: none; }
@media (forced-colors: active) { .otl-str-bar { border: 1px solid CanvasText; } .otl-str-bar > :is(i, b) { forced-color-adjust: none; } }
`;
