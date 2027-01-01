/** The "How old the best are" page (AgesApp.tsx). */
export const AGES_CSS = `
.otag-controls { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); }
.otag-controls .ot-seg button { min-height: 44px; min-width: 80px; }
.otag-scoring { display: flex; align-items: center; gap: var(--ot-space-3); }
.otag-note { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otag-note a { display: inline-flex; align-items: center; min-width: 44px; min-height: 44px; }
.otag-four { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-4); }
@media (min-width: 1000px) { .otag-four { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
.otag-chart { min-width: 0; }
.otag-pick { display: none; }
.otag-pick button { min-height: 44px; min-width: 64px; }
@media (max-width: 599px) {
  .otag-four { grid-template-columns: minmax(0, 1fr); }
  .otag-pick { display: inline-flex; }
  .otag-chart[data-picked="false"] { display: none; }
}
.otag-chart h3 { margin: 0 0 var(--ot-space-2); }
.otag-chart h4 { margin: var(--ot-space-3) 0 0; font-size: var(--ot-text-sm); color: var(--ot-muted); }
.otag-chart ul { list-style: none; margin: 0; padding: 0; }
.otag-chart > ul > li.ot-taps { position: relative; display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); }
.otag-bar { display: flex; align-items: center; gap: var(--ot-space-2); min-height: 28px; }
button.otag-bar { flex: 1; min-width: 0; min-height: 44px; padding: 0; border: 0; background: none; color: var(--ot-text); font: inherit; cursor: pointer; }
button.otag-bar:disabled { cursor: default; }
.otag-age { flex: 0 0 2ch; text-align: right; font-variant-numeric: tabular-nums; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otag-track { flex: 1; min-width: 0; height: 14px; }
@media (forced-colors: active) { .otag-track { border: 1px solid CanvasText; } .otag-track span { forced-color-adjust: none; background: CanvasText; } }
.otag-track span { display: block; height: 100%; min-width: 0; border-radius: var(--ot-radius-sm); background: var(--ot-accent-mark); }
.otag-count { flex: 0 0 8ch; white-space: nowrap; text-align: left; font-variant-numeric: tabular-nums; font-size: var(--ot-text-sm); }
.otag-faces { display: flex; flex-wrap: wrap; justify-content: flex-end; max-width: 45%; }
.otag-faces:empty { display: none; }
.otag-behind { flex-basis: 100%; }
/* Dozens of names under one bar would push the rest of the chart out of sight. */
div.otag-behind { max-height: 360px; overflow-y: auto; border-block: 1px solid var(--ot-line); }
button.otag-bar[aria-expanded="true"] .otag-age { color: var(--ot-text); font-weight: 700; }
.otag-names li { display: flex; align-items: center; gap: var(--ot-space-3); padding: var(--ot-space-1) 0; }
.otag-who { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otag-who a { display: inline-flex; align-items: center; min-height: 44px; min-width: 44px; color: var(--ot-text); font-weight: 700; }
`;
