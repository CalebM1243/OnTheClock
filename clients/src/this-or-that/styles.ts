/** This or that's own styles: two cards side by side, which fit a 360 px phone. */
export const THIS_OR_THAT_CSS = `
.ott-setup { display: flex; flex-direction: column; gap: var(--ot-space-3); max-width: 320px; }
.ott-setup label { display: flex; flex-direction: column; gap: var(--ot-space-1); }
.ott-ask { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.ott-ask h2 { margin: 0; font-size: var(--ot-text-lg); }
.ott-cards { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-2); max-width: 560px; }
.ott-side { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-2); min-width: 0; }
:is(#app, .ots-frame) .ott-card { flex: 1; width: 100%; min-width: 0; display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-1); padding: var(--ot-space-4) var(--ot-space-2); border: 1px solid var(--ot-line); border-top: 6px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: var(--ot-surface); color: var(--ot-text); text-align: center; overflow-wrap: anywhere; cursor: pointer; }
:is(#app, .ots-frame) .ott-card:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
:is(#app, .ots-frame) .ott-card:active { background: color-mix(in srgb, var(--ot-text) 9%, var(--ot-surface)); }
.ott-card small { color: var(--ot-muted); }
.ott-card .ott-points { min-height: 2.6em; }
:is(#app, .ots-frame) .ott-side .ot-tap { line-height: normal; }
.ott-side .ot-tap::after { display: none; }
.ott-more { display: inline-block; padding: var(--ot-space-2) var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); font-size: var(--ot-text-sm); }
.ott-side .ot-tap:focus-visible .ott-more { outline: 2px solid var(--ot-focus); }
.ott-row { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.ott-count { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
:is(#app, .ots-frame) .ott-main { min-height: var(--ot-control); padding: var(--ot-space-2) var(--ot-space-4); border: 0; border-radius: var(--ot-radius-md); background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
:is(#app, .ots-frame) .ott-main:disabled { opacity: .55; }
.ott-list { margin: 0; padding-left: var(--ot-space-5); max-width: 560px; }
.ott-list li { padding: var(--ot-space-1) 0; border-bottom: 1px solid var(--ot-line); }
.ott-name { margin-right: var(--ot-space-2); }
.ott-move { color: var(--ot-muted); font-size: var(--ot-text-sm); white-space: nowrap; }
.ott-save { display: flex; flex-direction: column; align-items: flex-start; gap: var(--ot-space-2); }
`;
