/** This or that's own styles: two cards side by side, which fit a 360 px phone. */
export const THIS_OR_THAT_CSS = `
.ott-setup, .ott-ask { width: 100%; max-width: 960px; margin-inline: auto; }
.ott-setup { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-4); }
.ott-choice { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-2); }
.ott-choice p { margin: 0; font-weight: 700; }
.ott-choice .ot-chips { justify-content: center; }
.ott-go { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-2); width: 100%; }
.ott-go h2 { margin: var(--ot-space-3) 0 0; font-size: var(--ot-text-lg); }
:is(#app, .ots-frame) .ott-setup > button { min-width: 200px; }
.ott-ask { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-3); }
.ott-ask h2 { margin: 0; font-size: var(--ot-text-lg); text-align: center; }
.ott-progress { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-1); width: 100%; max-width: 480px; }
.ott-bar { width: 100%; height: 6px; overflow: hidden; border-radius: var(--ot-radius-pill); background: var(--ot-line); }
.ott-bar span { display: block; height: 100%; background: var(--ot-text); }
.ott-cards { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-2); width: 100%; }
.ott-or { display: none; }
.ott-side { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-2); min-width: 0; }
:is(#app, .ots-frame) .ott-card { flex: 1; width: 100%; min-width: 0; display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-1); padding: var(--ot-space-4) var(--ot-space-2); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-lg); background: linear-gradient(165deg, color-mix(in srgb, color-mix(in srgb, var(--team) 58%, var(--ot-surface)) var(--ot-team-wash), var(--ot-surface)), color-mix(in srgb, color-mix(in srgb, var(--team) 12%, var(--ot-surface)) var(--ot-team-wash), var(--ot-surface)) 75%); box-shadow: var(--ot-card-shadow); color: var(--ot-text); text-align: center; overflow-wrap: anywhere; cursor: pointer; }
:is(#app, .ots-frame) .ott-card:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
:is(#app, .ots-frame) .ott-card:active { filter: brightness(.92); }
.ott-card .op-pic { --d: 96px; margin-bottom: var(--ot-space-2); }
.ott-card strong { font-size: var(--ot-text-lg); }
.ott-card small { color: var(--ot-text); }
.ott-card .ott-points { min-height: 2.6em; }
:is(#app, .ots-frame) .ott-side .ot-tap { line-height: normal; }
.ott-side .ot-tap::after { display: none; }
.ott-more { display: inline-block; padding: var(--ot-space-2) var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); font-size: var(--ot-text-sm); }
.ott-side .ot-tap:focus-visible .ott-more { outline: 2px solid var(--ot-focus); }
.ott-row { display: flex; flex-wrap: wrap; justify-content: center; gap: var(--ot-space-2); }
.ott-count { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); text-align: center; }
.ott-keys { display: none; }
@media (min-width: 720px) {
  .ott-cards { grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); align-items: stretch; gap: var(--ot-space-4); }
  .ott-or { display: block; align-self: center; color: var(--ot-muted); }
  :is(#app, .ots-frame) .ott-card { padding: var(--ot-space-5); }
  .ott-card .op-pic { --d: 144px; }
}
@media (min-width: 720px) and (hover: hover) { .ott-keys { display: block; } }
:is(#app, .ots-frame) .ott-main { min-height: var(--ot-control); padding: var(--ot-space-2) var(--ot-space-4); border: 0; border-radius: var(--ot-radius-md); background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
:is(#app, .ots-frame) .ott-main:disabled { opacity: .55; }
.ott-list { display: flex; flex-direction: column; gap: var(--ot-space-1); width: 100%; max-width: 640px; margin: 0; padding: 0; list-style: none; }
.ott-list li { display: grid; grid-template-columns: 3ch auto minmax(0, 1fr) auto; align-items: center; gap: var(--ot-space-2); min-height: 56px; padding: var(--ot-space-1) var(--ot-space-3) var(--ot-space-1) var(--ot-space-2); box-sizing: border-box; border-radius: var(--ot-radius-md); background: linear-gradient(90deg, color-mix(in srgb, color-mix(in srgb, var(--team) 30%, var(--ot-surface)) var(--ot-team-wash), var(--ot-surface)), var(--ot-surface) 62%); box-shadow: var(--ot-card-shadow); }
.ott-place { color: var(--ot-muted); font-variant-numeric: tabular-nums; text-align: right; }
.ott-who { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.ott-name { font-weight: 700; }
.ott-meta { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ott-move { color: var(--ot-muted); font-size: var(--ot-text-sm); white-space: nowrap; }
.ott-keepsave { position: sticky; top: 0; z-index: 2; width: 100%; max-width: 640px; padding: var(--ot-space-2) 0; background: var(--ot-bg); }
.ott-save { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-2); text-align: center; }
.ott-save p { margin: 0; }
`;
