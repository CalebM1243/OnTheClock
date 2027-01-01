/** "Your call" in the player view. Loaded with it. */
export const YOUR_CALL_CSS = `
.otcl { border-bottom: 1px solid var(--ot-line); }
.otcl summary { display: flex; align-items: center; gap: var(--ot-space-2); min-height: var(--ot-control); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; line-height: 1.2; cursor: pointer; }
.otcl summary small { margin-left: auto; color: var(--ot-text-2); font-family: var(--ot-font); font-size: var(--ot-text-sm); font-weight: 400; text-align: right; }
.otcl summary:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; border-radius: var(--ot-radius-sm); }
.otcl-body { display: flex; flex-direction: column; gap: var(--ot-space-3); padding: var(--ot-space-1) 0 var(--ot-space-4); }
.otcl-body p { margin: 0; }
.otcl-body .ot-btn { align-self: flex-start; }
.otcl .otcl-small { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otcl .otcl-problem { color: var(--ot-bad); }
.otcl-games { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-2); font-weight: 600; }
.otcl-step { display: inline-flex; align-items: center; border: 1px solid var(--ot-field); border-radius: var(--ot-radius-md); }
.otcl-step button { display: grid; place-items: center; width: var(--ot-control); height: var(--ot-control); padding: 0; border: 0; border-radius: var(--ot-radius-md); background: none; color: var(--ot-text); cursor: pointer; }
.otcl-step button:disabled { color: var(--ot-muted); opacity: .5; cursor: default; }
.otcl-step button:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: -2px; }
.otcl-step svg { width: 20px; height: 20px; }
.otcl-step output { min-width: 2ch; font-family: var(--ot-font-head); font-size: var(--ot-text-xl); font-weight: 700; font-variant-numeric: tabular-nums; text-align: center; }
.otcl-good { min-width: 0; margin: 0; padding: 0; border: 0; }
.otcl-good legend { margin-bottom: var(--ot-space-2); padding: 0; font-weight: 600; }
.otcl-good > div { display: grid; grid-template-columns: repeat(auto-fit, minmax(3.6em, 1fr)); gap: 2px; padding: 2px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: var(--ot-inset); }
.otcl-good label { position: relative; display: grid; place-items: center; min-height: var(--ot-control); padding: var(--ot-space-1); border-radius: var(--ot-radius-sm); color: var(--ot-text-2); font-size: var(--ot-text-sm); font-weight: 600; line-height: 1.2; text-align: center; cursor: pointer; }
.otcl-good label:has(input:checked) { background: var(--ot-text); color: var(--ot-bg); }
.otcl-good label:has(input:focus-visible) { outline: 2px solid var(--ot-focus); outline-offset: 1px; }
.otcl-good input[type="radio"] { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
@media (forced-colors: active) { .otcl-good label:has(input:checked) { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
.otcl-numbers { display: grid; grid-template-columns: repeat(auto-fit, minmax(8em, 1fr)); gap: var(--ot-space-2); margin: 0; }
.otcl-numbers > div { padding: var(--ot-space-2) var(--ot-space-3); border-radius: var(--ot-radius-md); background: var(--ot-tile); box-shadow: inset 0 0 0 1px var(--ot-tile-edge); }
.otcl-numbers dt { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otcl-numbers dd { margin: 0; font-variant-numeric: tabular-nums; }
.otcl-numbers strong { font-family: var(--ot-font-head); font-size: var(--ot-text-xl); }
`;
