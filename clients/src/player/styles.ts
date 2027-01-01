import { SHEET_MOTION } from "../ui/leave";

/** The player view (PlayerSheet.tsx): its script brings these with it. */
export const SHEET_CSS = `${SHEET_MOTION}
/* A laptop keeps its scroll bar: taking it away would move the page sideways. */
@media (max-width: 699px) { html:has(dialog.otv[open]) { overflow: hidden; } }
.otv { position: fixed; inset: auto 0 0; width: 100%; max-width: none; max-height: min(88vh, 88dvh); margin: 0; padding: 0; box-sizing: border-box; border: 0; overflow: auto; overscroll-behavior: contain; border-radius: var(--ot-radius-lg) var(--ot-radius-lg) 0 0; background: var(--ot-surface); color: var(--ot-text); font-family: var(--ot-font); font-size: var(--ot-text-base); line-height: 1.45; animation: ot-sheet-in var(--ot-slow) cubic-bezier(.2,.7,.2,1); }
.otv::backdrop { background: rgb(0 0 0 / .55); animation: ot-in var(--ot-slow) ease-out; }
.otv[data-leaving] { animation: ot-sheet-out .15s ease-in forwards; }
.otv[data-leaving]::backdrop { animation: ot-out .15s ease-in forwards; }
.otv :is(h2, h3, p, dl, dd) { margin: 0; }
.otv-head { position: relative; touch-action: none; display: grid; grid-template-columns: auto minmax(0, 1fr) var(--ot-control); gap: 0 var(--ot-space-4); align-items: center; padding: var(--ot-space-5) var(--ot-space-3) var(--ot-space-4) var(--ot-space-4); background: linear-gradient(100deg, color-mix(in srgb, color-mix(in srgb, var(--team) 50%, var(--ot-surface)) var(--ot-team-wash), var(--ot-surface)), color-mix(in srgb, color-mix(in srgb, var(--team) 14%, var(--ot-surface)) var(--ot-team-wash), var(--ot-surface)) 82%); }
/* Close stays in reach while the rest scrolls. */
@media (max-width: 699px) and (min-height: 560px) { .otv-head { position: sticky; top: 0; z-index: 3; } }
.otv-grab { position: absolute; top: 8px; left: 50%; width: 36px; height: 4px; margin-left: -18px; border-radius: var(--ot-radius-pill); background: color-mix(in srgb, var(--ot-text) 45%, transparent); }
.otv-head .op-pic { --d: 80px; }
@media (max-width: 359px) { .otv-head { column-gap: var(--ot-space-3); } .otv-head .op-pic { --d: 56px; } }
.otv-head h2 { font-family: var(--ot-font-head); font-size: min(var(--ot-text-title), 12vw); font-weight: 700; line-height: 1.02; overflow-wrap: anywhere; }
.otv .otv-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 4px var(--ot-space-2); margin-top: 6px; font-weight: 600; font-size: var(--ot-text-sm); color: var(--ot-text); }
.otv-hurt { padding: 1px 7px; border-radius: var(--ot-radius-sm); background: var(--ot-bad-bg); color: var(--ot-bad); font-size: var(--ot-text-xs); font-weight: 700; line-height: 1.5; }
.otv-hurt[data-quiet="true"] { background: var(--ot-raised); color: var(--ot-text); }
/* Padding taken back by the margin: a 44 px tap area that takes no room, so the card can't grow. */
.otv .otv-club { display: inline-block; box-sizing: content-box; min-width: 18px; padding: 12px 13px; margin: -12px -13px; color: var(--ot-link); text-align: center; text-decoration: underline; }
.otv .otv-owner { margin-top: 6px; color: var(--ot-text); font-size: var(--ot-text-sm); font-weight: 600; overflow-wrap: anywhere; }
.otv .otv-practice { margin-top: 6px; font-size: var(--ot-text-sm); }
.otv .otv-practice a { display: inline-block; padding: 12px 0; margin: -12px 0; color: var(--ot-link); font-weight: 600; }
.otv .otv-practice small { display: block; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otv .otv-take { position: sticky; bottom: 0; z-index: 2; margin: 0; padding: var(--ot-space-2) 0 max(var(--ot-space-2), env(safe-area-inset-bottom)); background: var(--ot-surface); text-align: center; }
.otv-take .ot-btn { width: 100%; }
.otv-close { align-self: start; display: grid; place-items: center; width: var(--ot-control); height: var(--ot-control); margin: -8px 0 0; padding: 0; border: 0; border-radius: 50%; background: none; color: var(--ot-text); cursor: pointer; }
.otv-close svg { width: 22px; height: 22px; }
/* Room for the star from the start: it comes a moment after his numbers. */
.otv-tools { align-self: start; display: flex; flex-direction: column; min-height: calc(2 * var(--ot-control)); margin: -8px 0 -12px; }
.otv-tools .otv-close { margin: 0; }
.otv-follow[aria-pressed="true"] svg { fill: currentColor; }
.otv .otv-unsaved { margin: var(--ot-space-2) var(--ot-space-4) 0; }
.otv-close:hover { background: color-mix(in srgb, var(--ot-text) 14%, transparent); }
.otv :is(button, a, [tabindex]):focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
/* His numbers came: the waiting shapes fade off them, so nothing is empty in between. */
.otv-body[data-came] :is(.otv-tile, .otv-chart) { position: relative; }
.otv-body[data-came] :is(.otv-tile, .otv-chart)::after { content: ""; position: absolute; inset: 0; border-radius: var(--ot-radius-md); background: var(--ot-raised); opacity: 0; pointer-events: none; animation: otv-off var(--ot-fast) ease-out; }
.otv-body[data-came] :is(.otv-bars, .otv-actions, .otv-folds, .otv-source) { animation: ot-in var(--ot-fast) ease-out; }
@keyframes otv-off { from { opacity: 1; } }
.otv-body { display: flex; flex-direction: column; gap: var(--ot-space-5); padding: var(--ot-space-4) var(--ot-space-4) max(var(--ot-space-5), env(safe-area-inset-bottom)); }
.otv-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(5.8em, 1fr)); row-gap: var(--ot-space-3); padding-block: var(--ot-space-3); border-block: 1px solid var(--ot-line); }
/* Four tiles stand two by two: three in a row would leave one alone under them. */
.otv-tiles:has(> :nth-child(4)) { grid-template-columns: repeat(2, minmax(0, 1fr)); }
/* One strip of numbers with rules between them, not a box around each. */
.otv-tile { padding: 0 var(--ot-space-3); box-shadow: -1px 0 0 var(--ot-line); min-width: 0; }
/* The left column lines up with the text above and below it. */
.otv-tiles > .otv-tile:first-child, .otv-tiles:has(> :nth-child(4)) > .otv-tile:nth-child(3) { padding-left: 0; box-shadow: none; }
.otv-tile dt { color: var(--ot-muted); font-size: var(--ot-text-sm); line-height: 1.25; }
.otv-tile strong { display: block; margin-top: 2px; font-family: var(--ot-font-head); font-size: var(--ot-text-xl); font-weight: 700; line-height: 1.2; font-variant-numeric: tabular-nums; }
.otv-tile span { display: block; color: var(--ot-text-2); font-size: var(--ot-text-xs); line-height: 1.35; overflow-wrap: anywhere; }
.otv-tile span[data-live="true"] { color: var(--ot-good); }
/* Two lines' height from the start, so the answer moves nothing when it comes. */
.otv-help { min-height: calc(var(--ot-text-lg) * 1.3 + var(--ot-text-sm) * 1.6); }
.otv .otv-help-line { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 var(--ot-space-2); font-size: var(--ot-text-lg); font-weight: 700; line-height: 1.3; }
.otv-help-line small { color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 400; }
.otv .otv-help-under { display: flex; flex-wrap: wrap; align-items: center; gap: 0 var(--ot-space-2); color: var(--ot-text-2); font-size: var(--ot-text-sm); line-height: 1.6; overflow-wrap: anywhere; }
.otv-help[data-wait] { border-radius: var(--ot-radius-md); background: var(--ot-raised); }
/* A short phone still shows the button to the site under it. */
@media (max-width: 699px) and (max-height: 720px) { .otv-body:has(.otv-help) { gap: var(--ot-space-3); } .otv-body:has(.otv-help) .otv-plot { height: 90px; } .otv-body:has(.otv-help):has(.otv-did) .otv-plot { height: 72px; } .otv-body:has(.otv-help):has(.otv-latest) .otv-key { display: none; } .otv-body:has(.otv-help):has(.otv-latest) .otv-plot { height: 68px; } }
.otv .otv-latest { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 0.35em; margin: calc(-1 * var(--ot-space-2)) 0; color: var(--ot-text-2); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
/* The dot ends the part before it, so a second line never starts with one. */
.otv-latest span:not(:last-child)::after { content: " \\00b7"; color: var(--ot-muted); }
.otv-chart-head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 0 var(--ot-space-3); }
.otv-chart h3 { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; line-height: 1.3; }
.otv .otv-read { color: var(--ot-text-2); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otv-read strong { color: var(--ot-text); }
.otv-chart { --bar: color-mix(in srgb, var(--ot-text) var(--lift), var(--club)); }
.otv .otv-did { margin: 2px 0 0; min-height: 1.45em; min-height: 1lh; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otv-bars { margin: var(--ot-space-3) calc(-1 * var(--ot-space-4)) 0; padding: 0 var(--ot-space-4); overflow-x: auto; overscroll-behavior-x: contain; scrollbar-width: none; scroll-padding: 0 var(--ot-space-4); touch-action: pan-x pan-y; cursor: default; }
/* A mouse needs something to drag. */
@media (hover: hover) and (pointer: fine) { .otv-bars { scrollbar-width: thin; scrollbar-color: var(--ot-line-strong) transparent; } }
.otv .otv-bars:focus-visible { outline-offset: -2px; }
.otv-cols { display: flex; width: max-content; min-width: 100%; }
/* Wide enough for "@NYG" at any text size. A long season shows part of the next week, so it can be seen to go on. */
.otv-col { flex: 1 0 2.9em; min-width: 0; display: flex; flex-direction: column; align-items: stretch; text-align: center; font-size: var(--ot-text-xs); }
.otv-bars[data-long="true"] .otv-col { flex-basis: max(2.9em, 44px); }
.otv-plot { position: relative; display: flex; flex-direction: column; align-items: center; justify-content: flex-end; height: 104px; padding: calc(var(--ot-text-sm) + 8px) 0 0; border-bottom: 1px solid var(--ot-axis); }
.otv-bar { display: block; flex: none; box-sizing: border-box; width: 22px; border-radius: 2px 2px 0 0; background: var(--bar); }
.otv-pts { padding-bottom: 3px; font-family: var(--ot-font-head); font-size: var(--ot-text-sm); font-weight: 700; line-height: 1.1; color: var(--ot-text); font-variant-numeric: tabular-nums; }
.otv-col[data-ahead="true"] .otv-pts { color: var(--ot-muted); }
.otv-col[data-ahead="true"] .otv-bar { background: color-mix(in srgb, var(--ot-other) 14%, transparent); border: 1.5px solid var(--ot-other); border-bottom: 0; }
.otv-col[data-live="true"] .otv-bar { border-top: 2px dashed var(--ot-text); background-clip: padding-box; }
.otv-col[data-picked="true"] .otv-plot { background: var(--ot-raised); }
.otv-none { width: 8px; height: 2px; margin-bottom: 4px; background: var(--ot-muted); }
.otv-wk { padding-top: 4px; line-height: 1.35; color: var(--ot-chart-label); font-variant-numeric: tabular-nums; }
.otv-vs { min-height: 1.35em; line-height: 1.35; color: var(--ot-muted); white-space: nowrap; }
.otv-col[data-picked="true"] .otv-wk { color: var(--ot-text); font-weight: 700; }
.otv .otv-key { display: flex; align-items: center; gap: 6px; margin-top: var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otv-key i { width: 10px; height: 10px; border-radius: 2px; background: var(--bar); box-sizing: border-box; }
.otv-key i[data-ahead="true"] { margin-left: var(--ot-space-2); background: none; border: 1.5px solid var(--ot-other); }
.otv .otv-standing h3 { margin-bottom: var(--ot-space-3); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; line-height: 1.3; }
.otv .otv-standing p, .otv .otv-usual { font-size: var(--ot-text-base); line-height: 1.45; }
.otv .otv-standing p + p { margin-top: 2px; }
/* The room under the bars is for his rank. */
.otv-drop-chart { display: flex; align-items: flex-end; gap: 2px; height: 72px; margin-bottom: calc(var(--ot-text-xs) * 1.4 + var(--ot-space-3)); }
.otv-drop { position: relative; display: flex; flex: 1 1 0; align-items: flex-end; min-width: 0; max-width: 10px; height: 100%; }
.otv-drop[data-gap="true"] { margin-left: 4px; }
.otv-drop i { display: block; width: 100%; min-height: 2px; border-radius: 2px 2px 0 0; background: var(--ot-line-strong); }
.otv-drop[data-him="true"] i { background: var(--ot-text); }
.otv-drop b { position: absolute; top: calc(100% + 4px); left: 50%; font-size: var(--ot-text-xs); line-height: 1.4; white-space: nowrap; }
.otv .otv-near { margin: 0; padding: 0; list-style: none; }
.otv .otv-near-row { display: flex; align-items: center; gap: var(--ot-space-3); box-sizing: border-box; width: 100%; min-height: var(--ot-control); margin: 0; padding: 6px var(--ot-space-2); border: 0; border-radius: var(--ot-radius-md); background: none; color: inherit; font: inherit; text-align: left; }
.otv .otv-near button { cursor: pointer; }
.otv .otv-near button:hover { background: var(--ot-raised); }
.otv .otv-near [aria-current] { background: var(--ot-tile); box-shadow: inset 0 0 0 1px var(--ot-tile-edge); }
.otv-near-name { flex: 1; min-width: 0; overflow-wrap: anywhere; font-weight: 600; }
.otv-near-name small { color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 400; }
.otv-near-name .otv-near-hurt { color: var(--ot-bad); font-weight: 700; }
.otv-near-value { font-variant-numeric: tabular-nums; }
.otv-actions { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.otv-actions .ot-btn { flex: 1 1 auto; }
.otv-log, .otv-past-box { border-top: 1px solid var(--ot-line); }
.otv-folds:has(details) { border-bottom: 1px solid var(--ot-line); }
.otv-folds details[open] { padding-bottom: var(--ot-space-4); }
.otv-log summary, .otv-past-box summary { display: flex; align-items: center; gap: var(--ot-space-2); min-height: var(--ot-control); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; line-height: 1.2; cursor: pointer; }
.otv-folds summary small { margin-left: auto; text-align: right; }
.otv :is(.otv-log, .otv-past-box) summary small { color: var(--ot-muted); font-family: var(--ot-font); font-size: var(--ot-text-xs); font-weight: 400; }
.otv .otv-log summary:focus-visible, .otv .otv-past-box summary:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; border-radius: var(--ot-radius-sm); }
.otv-log ol { margin: 0; padding: 0; list-style: none; font-variant-numeric: tabular-nums; }
.otv-log li { display: grid; grid-template-columns: 4.6em minmax(0, 1fr) auto; gap: 0 var(--ot-space-2); align-items: baseline; padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); font-size: var(--ot-text-sm); }
.otv-log-wk { color: var(--ot-text-2); }
.otv-log li strong { font-family: var(--ot-font-head); font-size: var(--ot-text-base); text-align: right; }
.otv-log li[data-none="true"] strong { color: var(--ot-muted); font-family: var(--ot-font); font-size: var(--ot-text-sm); font-weight: 400; }
.otv-log-did { grid-column: 1 / -1; color: var(--ot-text-2); font-size: var(--ot-text-xs); line-height: 1.5; overflow-wrap: anywhere; }
.otv .otv-note { color: var(--ot-text-2); }
.otv .otv-tap-points { display: inline-flex; align-items: center; justify-content: end; min-height: 44px; min-width: 44px; margin: -10px 0; padding: 0; border: 0; background: none; color: inherit; font: inherit; cursor: pointer; }
.otv .otv-tap-points strong { text-decoration: underline dotted; text-underline-offset: 3px; }
.otv .otv-tap-points:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; border-radius: var(--ot-radius-sm); }
.otv-parts { grid-column: 1 / -1; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otv .otv-parts dl { margin: 0; }
.otv-parts dl div { display: flex; justify-content: space-between; gap: var(--ot-space-3); padding: 2px 0; }
.otv .otv-parts dd { margin: 0; font-variant-numeric: tabular-nums; }
.otv-parts .otv-parts-total { border-top: 1px solid var(--ot-line); color: var(--ot-text); font-weight: 700; }
.otv .otv-parts p { margin: var(--ot-space-1) 0 0; }
.otv .otv-source { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otv .otv-steady-words { margin-top: var(--ot-space-2); color: var(--ot-text-2); font-size: var(--ot-text-sm); }
/* As tall as four tiles, a row of buttons and his weeks. */
.otv-wait i { display: block; height: 162px; border-radius: var(--ot-radius-md); background: var(--ot-raised); }
.otv-wait-ways i { height: var(--ot-control); }
.otv-wait-chart i { height: 236px; }
/* A laptop: a panel down the right edge, from under the page's menu while that is in view. */
@media (min-width: 700px) {
  .otv { inset: var(--otv-top, 0) 0 auto auto; width: 400px; height: fit-content; max-height: calc(100dvh - var(--otv-top, 0px)); border-radius: var(--ot-radius-lg) 0 0 var(--ot-radius-lg); box-shadow: 0 12px 40px rgb(0 0 0 / .35); animation-name: ot-side-in; }
  .otv[data-leaving] { animation-name: ot-side-out; }
  .otv::backdrop { background: rgb(0 0 0 / .32); }
  .otv-grab { display: none; }
  .otv[data-place="left"] { inset: var(--otv-top, 0) auto auto 0; border-radius: var(--ot-radius-lg); max-height: calc(100dvh - 16px); }
  .otv[data-place="rail"] { width: 320px; }
  /* In a draft the advice stays as bright as it was: no shade on a computer. */
  .otv[data-place]::backdrop { background: transparent; }
}
@media (forced-colors: active) { .otv { border: 1px solid CanvasText; } .otv-bar, .otv-key i, .otv-drop i { forced-color-adjust: none; } .otv-close { border: 1px solid; } }
/* The Board's "Add to plan", under his head. */
.otv-in > .otbp-to { padding: var(--ot-space-3) var(--ot-space-4) 0; }
.otv-steps { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-2); padding: var(--ot-space-1) var(--ot-space-2) 0; }
/* A quiet pager: the player comes first, the list he stands in second. */
:is(#app, .ots-frame) .otv-steps .otv-step { border-color: transparent; background: transparent; box-shadow: none; color: var(--ot-link); }
.otv-steps p { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otv-step[aria-disabled="true"] { opacity: .45; cursor: default; }
`;
