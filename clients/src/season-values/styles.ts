export const SEASON_VALUES_CSS = `
.ots-values-choices, .ots-values-filters { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); margin: var(--ot-space-2) 0; }
.ots-values-choices label, .ots-values-filters label { display: flex; align-items: center; gap: var(--ot-space-2); font-size: var(--ot-text-sm); font-weight: 600; }
.ots-values-choices select, .ots-values-filters select { min-height: 44px; font: inherit; font-size: var(--ot-text-md); }
.ots-values-filters .ot-chips { gap: var(--ot-space-1); }
.ot-chips .ots-values-chip { min-width: 44px; padding: 0 var(--ot-space-2); }
.ots-values-tabs { display: flex; flex-wrap: wrap; }
.ots-frame .ots-values-list { list-style: none; margin: var(--ot-space-2) 0; padding: 0 var(--ot-space-3); max-width: 46em; }
.ots-values-row { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 0 var(--ot-space-3); align-items: start; padding: var(--ot-space-3) 0; border-top: 1px solid var(--ot-line); }
.ots-values-row:first-child { border-top: 0; }
.ots-values-who { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.ots-values-meta { display: flex; align-items: center; gap: var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-xs); }
.ots-values-words { font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.ots-values-figure { font: 700 var(--ot-text-xl)/1.1 var(--ot-font-head); font-variant-numeric: tabular-nums; color: var(--ot-good); }
.ots-values-figure[data-way="down"] { color: var(--ot-bad); }
@media (min-width: 900px) { .ots-frame .ots-values-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--ot-space-6); max-width: none; } .ots-values-row:nth-child(2) { border-top: 0; } }
@media (max-width: 19em) { .ots-values-row { grid-template-columns: auto minmax(0, 1fr); } .ots-values-figure { grid-column: 2; } }
@media (max-width: 360px) { .ots-values-choices { gap: var(--ot-space-2); } .ots-values-choices label { min-width: 0; } .ots-values-choices select { min-width: 0; font-size: var(--ot-text-sm); } .ot-chips .ots-values-chip { min-width: 36px; padding: 0 var(--ot-space-1); } .ots-frame .ots-values-tabs button { padding: 0 var(--ot-space-2); font-size: var(--ot-text-xs); } }
`;
