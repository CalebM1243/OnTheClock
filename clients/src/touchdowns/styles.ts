import { NARROW_CSS } from "../site/narrow.styles";

/** The touchdown luck page's styles, over the shared site look. */
export const TOUCHDOWNS_CSS = `${NARROW_CSS}
.ot-td-choices { display: grid; gap: var(--ot-space-3); grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); }
.ot-td-choices label { display: flex; flex-direction: column; gap: var(--ot-space-1); }
.ot-td-two { display: grid; gap: var(--ot-space-4); grid-template-columns: minmax(0, 1fr); align-items: start; }
@media (min-width: 900px) { .ot-td-two { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.ot-td-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ot-td-list li { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: var(--ot-space-1) var(--ot-space-2); padding: 8px 12px; border-radius: var(--ot-radius-md); background: linear-gradient(90deg, color-mix(in srgb, color-mix(in srgb, var(--team) 20%, var(--ot-inset)) var(--ot-team-wash), var(--ot-inset)), var(--ot-inset) 62%); }
.ot-td-list p { grid-column: 1 / -1; margin: 0; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.ot-td-mark { margin-left: 8px; padding: 0 6px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); font: 600 var(--ot-text-xs)/1.5 var(--ot-font); }
.ot-td-by { font: 700 var(--ot-text-title)/1 var(--ot-font-head); font-variant-numeric: tabular-nums; text-align: right; }
.ot-td-by small { display: block; font: 500 var(--ot-text-xs)/1.3 var(--ot-font); color: var(--ot-text-2); }
.ot-td-bar { grid-column: 1 / -1; position: relative; display: block; height: 6px; border-radius: 2px; background: var(--ot-line); }
.ot-td-bar::after { content: ""; position: absolute; left: 50%; top: -2px; bottom: -2px; width: 2px; background: var(--ot-text-2); }
.ot-td-bar i { position: absolute; top: 0; bottom: 0; left: 50%; background: var(--ot-good); }
.ot-td-bar[data-side="fewer"] i { left: auto; right: 50%; background: var(--ot-bad); }
.ot-td-credit { display: flex; flex-wrap: wrap; gap: var(--ot-space-4); margin: 0; }
.ot-td-credit a { display: inline-flex; align-items: center; min-height: 44px; }
@media (forced-colors: active) { .ot-td-bar { border: 1px solid; } .ot-td-bar i { forced-color-adjust: none; background: CanvasText !important; } }
`;
