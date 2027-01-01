/** "Where you may finish" on the Playoff odds tab. */
export const PLACES_CSS = `
.otl-places-big { display: flex; align-items: baseline; flex-wrap: wrap; gap: var(--ot-space-2); margin: 0; }
.otl-places-big strong { font-family: var(--ot-font-head); font-size: var(--ot-text-xl); line-height: 1.1; }
.otl-places-bars, .otl-places-last { list-style: none; margin: var(--ot-space-3) 0; padding: 0; font-variant-numeric: tabular-nums; }
.otl-places-bars li { display: grid; grid-template-columns: 3em minmax(0, 1fr) 5.5em; align-items: center; gap: var(--ot-space-2); font-size: var(--ot-text-sm); }
.otl-places-bars i { display: block; height: 10px; border-radius: var(--ot-radius-sm); background: var(--ot-series-1); }
.otl-places-bars span:last-child { text-align: right; white-space: nowrap; }
.otl-places-scroll { overflow-x: auto; margin: var(--ot-space-3) 0; }
/* The box around it scrolls, not the table (stats.styles makes tables scroll). */
.ots-frame .otl-places-grid { display: table; overflow: visible; margin: 0; width: 100%; border-collapse: collapse; font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otl-places-grid th, .otl-places-grid td { padding: var(--ot-space-1); border-bottom: 1px solid var(--ot-line); text-align: center; }
.otl-places-grid th[scope="row"] { min-width: 7em; max-width: 9em; overflow-wrap: anywhere; text-align: left; font-weight: 600; }
.otl-places-grid td { position: relative; min-width: 2.2em; background: color-mix(in srgb, var(--ot-series-1) calc(var(--share, 0) * 45%), transparent); }
.otl-places-grid [data-line="playoffs"] { border-right: 2px solid var(--ot-text); }
.otl-places-grid [data-line="rest"] { border-right: 2px dashed var(--ot-text-2); }
.otl-places-grid tr[data-mine] th { color: var(--ot-accent-mark); }
.otl-places-last li { display: flex; justify-content: space-between; gap: var(--ot-space-3); }
@media (forced-colors: active) { .otl-places-bars i { background: CanvasText; } }
`;
