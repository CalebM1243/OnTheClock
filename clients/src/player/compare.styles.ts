/** The comparison inside the player view (Compare.tsx): its script brings these with it. */
export const COMPARE_CSS = `
.otv-cmp-form label { display: block; margin-bottom: var(--ot-space-2); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; line-height: 1.3; overflow-wrap: anywhere; }
.otv-cmp-form div { display: flex; gap: var(--ot-space-2); }
.otv-cmp-form input { flex: 1 1 0; min-width: 0; min-height: var(--ot-control); box-sizing: border-box; padding: 0 var(--ot-space-3); border: 1px solid var(--ot-field); border-radius: var(--ot-radius-md); background: transparent; color: var(--ot-text); font: inherit; font-size: max(16px, 1em); }
.otv-cmp-form input:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.otv-cmp-said:empty { display: none; }
.otv .otv-cmp-said p { color: var(--ot-text-2); }
.otv-cmp-choices { display: flex; flex-direction: column; gap: var(--ot-space-2); margin: 0; padding: 0; list-style: none; }
.otv-cmp-choices button { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 var(--ot-space-2); width: 100%; min-height: var(--ot-control); padding: var(--ot-space-2) var(--ot-space-3); border: 0; border-radius: var(--ot-radius-md); background: var(--ot-tile); box-shadow: inset 0 0 0 1px var(--ot-tile-edge); color: var(--ot-text); font: inherit; text-align: left; cursor: pointer; }
.otv-cmp-choices button:hover { background: var(--ot-raised); }
.otv-cmp-choices span { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otv-cmp { --bar: color-mix(in srgb, var(--ot-text) var(--lift), var(--club)); display: flex; flex-direction: column; gap: var(--ot-space-5); }
.otv-cmp-table { font-variant-numeric: tabular-nums; }
.otv-cmp-table [role="row"] { display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr) minmax(0, 1fr); gap: 0 var(--ot-space-2); align-items: center; padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); }
.otv-cmp-table .otv-cmp-names { align-items: end; padding: 0; border: 0; }
.otv-cmp-names [role="columnheader"] { padding-bottom: var(--ot-space-2); text-align: right; font-size: var(--ot-text-sm); font-weight: 700; line-height: 1.25; overflow-wrap: anywhere; box-shadow: inset 0 -3px 0 var(--bar); }
.otv-cmp-names .otv-cmp-him { display: flex; align-items: flex-end; justify-content: flex-end; gap: 6px; box-shadow: inset 0 -3px 0 var(--ot-other); }
.otv-cmp-him .op-pic { flex: none; }
.otv-cmp-him small { display: block; color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 400; }
.otv-cmp-table [role="rowheader"] { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otv-cmp-table [role="row"] > [role="cell"] { text-align: right; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); line-height: 1.2; color: var(--ot-text-2); }
.otv-cmp-table [data-lead="true"] { color: var(--ot-text); font-weight: 700; }
.otv-cmp-table [data-lead="true"]::before { content: ""; display: inline-block; width: 6px; height: 6px; margin-right: 6px; border-radius: 50%; background: var(--ot-good); vertical-align: middle; }
.otv-cmp-weeks h3 { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; line-height: 1.3; }
.otv-cmp-cols { display: flex; gap: 2px; margin: var(--ot-space-3) 0 0; padding: 0; list-style: none; }
.otv-cmp-cols li { flex: 1 1 0; min-width: 0; text-align: center; color: var(--ot-chart-label); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otv-cmp-plot { display: flex; align-items: flex-end; justify-content: center; gap: 1px; height: 96px; border-bottom: 1px solid var(--ot-axis); }
.otv-cmp-plot i { flex: 0 1 7px; min-width: 3px; box-sizing: border-box; border-radius: 2px 2px 0 0; background: var(--bar); }
.otv-cmp-plot i + i { background: var(--ot-other); }
.otv-cmp-plot i[data-ahead="true"] { background: none; border: 1.5px solid var(--bar); border-bottom: 0; }
.otv-cmp-plot i + i[data-ahead="true"] { border-color: var(--ot-other); }
.otv .otv-cmp-key { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; margin-top: var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otv-cmp-key i { width: 10px; height: 10px; box-sizing: border-box; border-radius: 2px; background: var(--bar); }
.otv-cmp-key i:not(:first-child) { margin-left: var(--ot-space-2); }
.otv-cmp-key i[data-b] { background: var(--ot-other); }
.otv-cmp-key i[data-ahead="true"] { background: none; border: 1.5px solid var(--ot-muted); }
@media (forced-colors: active) { .otv-cmp-plot i, .otv-cmp-key i { forced-color-adjust: none; } }
`;
