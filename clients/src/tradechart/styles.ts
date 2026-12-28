/** The trade chart's own styles, over the shared look. */
export const TRADE_CHART_CSS = `
.ottb-two { display: grid; margin-top: var(--ot-space-3); gap: var(--ot-space-4); grid-template-columns: repeat(auto-fit, minmax(min(260px, 100%), 1fr)); }
.ottb-pick { min-width: 0; }
.ottb-pick ul, .ottb-rows { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.ottb-pick li { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-2); padding: 0 0 0 10px; border-radius: var(--ot-radius-md); background: var(--ot-inset); }
.ottb-drop { min-width: 44px; min-height: 44px; border: 0; background: transparent; color: var(--ot-text-2); font: inherit; cursor: pointer; }
.ottb-sum { display: flex; justify-content: space-between; margin: var(--ot-space-2) 0 0; font-variant-numeric: tabular-nums; }
.ottb-sum strong { font: 700 var(--ot-text-xl)/1.2 var(--ot-font-head); }
.ottb-uneven { margin-top: var(--ot-space-3); padding: var(--ot-space-2) var(--ot-space-3); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line); }
.ottb-do { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); margin-top: var(--ot-space-3); }
.ottb-do > .ots-cardshare-open { margin: 0; }
.ottb-uneven p { margin: var(--ot-space-1) 0; }
.ottb-columns { display: grid; gap: var(--ot-space-3); grid-template-columns: repeat(4, minmax(0, 1fr)); align-items: start; }
.ottb-columns > section { grid-template-columns: minmax(0, 1fr); }
@media (max-width: 520px) { div.ottb-filters { display: flex; flex-wrap: nowrap; align-self: stretch; } div.ottb-filters button { flex: 1 1 0; min-width: 0; padding: 0; } }
.ot-seg + .ottb-rows { margin-top: var(--ot-space-3); }
.ottb-row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); padding: 6px 8px; border-radius: var(--ot-radius-md); background: var(--ot-inset); }
.ottb-row[data-mine] { box-shadow: inset 3px 0 0 var(--ot-accent); }
.ottb-row .ottb-who { flex: 1 1 150px; min-width: 0; }
.ottb-mine { margin-left: var(--ot-space-1); font-size: var(--ot-text-xs); color: var(--ot-muted); }
.ottb-value { display: flex; flex-direction: column; align-items: flex-end; min-width: 34px; font-variant-numeric: tabular-nums; }
.ottb-change { font-size: var(--ot-text-xs); color: var(--ot-muted); }
.ottb-put { display: inline-flex; gap: var(--ot-space-1); margin-left: auto; }
.ottb-more a { display: inline-flex; align-items: center; min-height: 44px; }
.ottb-side { min-width: 44px; min-height: 44px; border-radius: var(--ot-radius-sm); border: 1px solid var(--ot-line); background: transparent; color: var(--ot-text); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.ottb-side[aria-pressed="true"] { background: var(--ot-text); color: var(--ot-bg); }
.ottb-side:disabled { opacity: 0.45; cursor: default; }
`;
