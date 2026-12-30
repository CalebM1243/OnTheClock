/** The keeper page's styles, over the shared site look and the League page's forms. */
import { PHONE } from "../league/styles";

export const KEEPERS_CSS = `
.otk-fold > summary { font-weight: 600; }
.otk-fold[open] > summary { margin-bottom: var(--ot-space-2); }
.otk-fold > p { margin: 0; }
.otk-grid { display: grid; gap: var(--ot-space-3); grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); }
.otk-grid + .ot-btn { margin-top: var(--ot-space-3); }
.otk-grid label, .otk-search label, .otk-list label { display: flex; flex-direction: column; gap: var(--ot-space-1); }
.otk-grid label { justify-content: flex-end; }
.otk-hint { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 400; letter-spacing: 0; text-transform: none; }
.otk-two, .otk-side, .otk-more { display: flex; flex-direction: column; gap: var(--ot-space-4); min-width: 0; }
.otk-table td small { display: block; white-space: nowrap; }
.otk-two h2 { font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
@media (min-width: 900px) { .otk-two { display: grid; grid-template: auto 1fr / minmax(0, 5fr) minmax(0, 6fr); align-items: start; gap: var(--ot-space-4) var(--ot-space-5); } .otk-side { grid-area: 1 / 2 / span 2; position: sticky; top: var(--ot-space-4); } }
.otk-list { list-style: none; margin: 0 0 var(--ot-space-4); padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otk-list li { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: var(--ot-space-2); align-items: center; padding: 8px 4px 8px 12px; border-radius: var(--ot-radius-md); background: linear-gradient(90deg, color-mix(in srgb, color-mix(in srgb, var(--team) 20%, var(--ot-inset)) var(--ot-team-wash), var(--ot-inset)), var(--ot-inset) 62%); }
.otk-list label { flex-direction: row; align-items: center; gap: 8px; font-size: var(--ot-text-xs); } .otk-list label input { width: 56px; min-width: 0; text-align: center; font-weight: 700; }
.otk-list li > .ot-taps { flex: 1 1 10em; min-width: 0; }
.otk-remove { flex: none; width: 44px; height: 44px; padding: 0; border: 0; border-radius: var(--ot-radius-md); background: none; color: var(--ot-muted); font-size: var(--ot-text-lg); line-height: 1; cursor: pointer; } .otk-remove:hover { color: var(--ot-text); background: var(--ot-raised); }
@media (max-width: 520px) { .otk-list label { flex-direction: column; align-items: flex-start; gap: 2px; } }
.otk-fill { display: flex; flex-direction: column; align-items: stretch; gap: var(--ot-space-2); margin-bottom: var(--ot-space-4); }
.otk-fill-from { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otk-problem { margin: var(--ot-space-3) 0 0; padding: 4px 0 4px 10px; border-left: 3px solid var(--ot-bad); color: var(--ot-text); font-size: var(--ot-text-base); }
.otk-fill-problem, .otk-replace { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); } .otk-fill-problem p, .otk-replace p { flex: 1 0 100%; margin: 0; }
.otk-replace { margin: var(--ot-space-3) 0; }
.ots-card .otk-filled { margin: 0 0 var(--ot-space-3); } .otk-filled:focus:not(:focus-visible) { outline: none; }
@media (min-width: 640px) { .otk-fill > .ot-btn { align-self: flex-start; } }
.otk-search { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otk-found { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.otk-found button { display: flex; align-items: center; justify-content: space-between; width: 100%; min-height: 56px; padding: 6px 14px 6px 10px; text-align: left; border-radius: var(--ot-radius-md); border: 1px solid transparent; background: var(--ot-inset); color: var(--ot-text); }
.otk-found button:hover { border-color: var(--ot-accent-line); background: var(--ot-raised); }
.otk-plus { font: 700 var(--ot-text-xl)/1 var(--ot-font-head); color: var(--ot-link); }
.otk-kept { list-style: none; margin: var(--ot-space-4) 0 0; padding: 0; display: grid; gap: var(--ot-space-2); }
.otk-kept li { display: flex; align-items: center; gap: 14px; min-height: 96px; box-sizing: border-box; padding: 14px 16px 14px 14px; border-radius: var(--ot-radius-lg); background: linear-gradient(100deg, color-mix(in srgb, color-mix(in srgb, var(--team) 58%, var(--ot-surface)) var(--ot-team-wash), var(--ot-surface)), color-mix(in srgb, color-mix(in srgb, var(--team) 12%, var(--ot-surface)) var(--ot-team-wash), var(--ot-surface)) 78%); box-shadow: var(--ot-card-shadow); }
.otk-kept-who { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; gap: 4px; color: var(--ot-text); font-size: var(--ot-text-sm); } .otk-kept-who strong { font: 700 var(--ot-text-xl)/1.05 var(--ot-font-head); overflow-wrap: anywhere; }
.otk-kept-gain { font: 700 var(--ot-text-display)/1 var(--ot-font-head); font-variant-numeric: tabular-nums; text-align: right; } .otk-kept-gain small { display: block; margin-top: 2px; font: 500 var(--ot-text-xs)/1 var(--ot-font); color: var(--ot-text-2); }
.otk-bar { display: block; width: 64px; height: 5px; margin: 5px 0 0 auto; border-radius: 2px; background: var(--ot-line); overflow: hidden; } .otk-bar i { display: block; height: 100%; border-radius: 2px; background: var(--ot-good); } .otk-bar[data-below="true"] i { background: var(--ot-bad); }
.otk-verdict { font-size: var(--ot-text-md); margin: var(--ot-space-4) 0 var(--ot-space-2); }
.otk-keep { color: var(--ot-good); }
.otk-caption { text-align: left; color: var(--ot-muted); font-size: var(--ot-text-sm); padding-bottom: 6px; }
.otk-table th[scope="row"] { font-weight: 600; }
.otk-table .op-name { overflow-wrap: normal; } @media (max-width: 520px) { .otk-table .op-pic, .otk-table .op-meta { display: none; } .otk-table .ot-taps { min-height: 44px; } :is(#app, .ots-frame) .otk-table .ot-tap { position: absolute; inset: 0; margin: 0; padding: 0; } }
@media (max-width: 360px) { .otk-table .otk-bar { display: none; } .otk-table td small { white-space: normal; max-width: 34px; } .otk-table, .otk-table .op-name { font-size: var(--ot-text-xs); } .otk-table th, .otk-table td { padding-right: 4px; padding-left: 0; } .otk-table th[scope="col"] { letter-spacing: 0; } .otk-kept li { gap: 10px; padding: 12px; } .otk-kept .op-pic { --d: 40px; } .otk-kept-who strong { font-size: var(--ot-text-lg); } .otk-kept-gain { font-size: var(--ot-text-title); } }
.otk-table th.num, .otk-table td.num { text-align: right; }
@media (forced-colors: active) { .otk-bar { border: 1px solid; } .otk-bar i { forced-color-adjust: none; background: CanvasText !important; } }
.otk-rule { margin-top: var(--ot-space-3); }
.otk-others { list-style: none; margin: 0 0 var(--ot-space-3); padding: 0; display: grid; gap: var(--ot-space-2); } .otk-others li { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-2); min-height: 44px; } .otk-others .op-name { overflow-wrap: anywhere; } .otk-others-said { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otk-line { display: flex; flex-direction: column; align-items: flex-end; font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap; }
.otk-line small { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 400; }
.otk-stick { position: sticky; bottom: 0; z-index: 3; margin-top: var(--ot-space-3); padding: var(--ot-space-2) 0; background: var(--ot-surface); }
.otk-stick > .ot-btn { width: 100%; }
/* Never over the names a search found: they are what a tap is aimed at. */
.ots-card:has(.otk-found) > .otk-stick { position: static; }
@media ${PHONE} { html:has(.ot-bar) .otk-stick { bottom: calc(68px + env(safe-area-inset-bottom, 0px)); }
/* The app bar steps aside for the keyboard, and the button comes down with it. */
html:has(.ot-bar) body:has(input:focus) .otk-stick { bottom: 0; } }
@media (max-width: 359px) { .otk-list label { flex-direction: row; align-items: center; gap: 8px; } }
@media (min-width: 360px) { .otk-list li { flex-wrap: nowrap; }
.otk-list li > .ot-taps { flex: 1 1 0; min-width: 0; } }
`;
