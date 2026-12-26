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
.otv-head h2 { font-family: var(--ot-font-head); font-size: min(var(--ot-text-title), 12vw); font-weight: 700; line-height: 1.02; overflow-wrap: anywhere; }
.otv .otv-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 4px var(--ot-space-2); margin-top: 6px; font-weight: 600; font-size: var(--ot-text-sm); color: var(--ot-text); }
.otv-hurt { padding: 1px 7px; border-radius: var(--ot-radius-sm); background: var(--ot-bad-bg); color: var(--ot-bad); font-size: var(--ot-text-xs); font-weight: 700; line-height: 1.5; }
.otv-hurt[data-quiet="true"] { background: var(--ot-raised); color: var(--ot-text); }
.otv-close { align-self: start; display: grid; place-items: center; width: var(--ot-control); height: var(--ot-control); margin: -8px 0 0; padding: 0; border: 0; border-radius: 50%; background: none; color: var(--ot-text); cursor: pointer; }
.otv-close svg { width: 22px; height: 22px; }
.otv-close:hover { background: color-mix(in srgb, var(--ot-text) 14%, transparent); }
.otv :is(button, a, [tabindex]):focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.otv-body { display: flex; flex-direction: column; gap: var(--ot-space-5); padding: var(--ot-space-4) var(--ot-space-4) max(var(--ot-space-5), env(safe-area-inset-bottom)); }
.otv-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(5.8em, 1fr)); gap: var(--ot-space-2); }
.otv-tile { padding: var(--ot-space-3); border-radius: var(--ot-radius-md); background: var(--ot-tile); box-shadow: inset 0 0 0 1px var(--ot-tile-edge); min-width: 0; }
.otv-tile dt { color: var(--ot-muted); font-size: var(--ot-text-sm); line-height: 1.25; }
.otv-tile strong { display: block; margin-top: 2px; font-family: var(--ot-font-head); font-size: var(--ot-text-xl); font-weight: 700; line-height: 1.2; font-variant-numeric: tabular-nums; }
.otv-tile span { display: block; color: var(--ot-text-2); font-size: var(--ot-text-xs); line-height: 1.35; overflow-wrap: anywhere; }
.otv-actions { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.otv-actions .ot-btn { flex: 1 1 150px; }
.otv .otv-note { color: var(--ot-text-2); }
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
@media (forced-colors: active) { .otv { border: 1px solid CanvasText; } .otv-close { border: 1px solid; } }
`;
