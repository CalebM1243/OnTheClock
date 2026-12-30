import { SHEET_MOTION } from "../ui/leave";

/** The preview over This week: from the bottom on a phone, a panel on a laptop. */
export const PREVIEW_CSS = `${SHEET_MOTION}
.otl-pre { box-sizing: border-box; width: min(620px, 100vw - 2 * var(--ot-space-4)); max-height: min(90vh, 90dvh); padding: 0; overflow: auto; overscroll-behavior: contain; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-lg); background: var(--ot-surface); color: var(--ot-text); font-family: var(--ot-font); }
.otl-pre:focus { outline: none; }
.otl-pre::backdrop { background: rgb(0 0 0 / .55); }
.otl-pre[data-leaving] { animation: ot-out var(--ot-fast) ease-in forwards; }
html:has(.otl-pre[open]) { overflow: hidden; }
.otl-pre :is(h2, h3, p, ul) { margin: 0; }
.otl-pre-head { position: sticky; top: 0; z-index: 3; display: flex; align-items: center; justify-content: space-between; padding: var(--ot-space-3) var(--ot-space-3) var(--ot-space-2) var(--ot-space-4); background: var(--ot-surface); }
.otl-pre-close { display: grid; place-items: center; width: var(--ot-control); height: var(--ot-control); padding: 0; border: 0; border-radius: 50%; background: none; color: var(--ot-text); cursor: pointer; }
.otl-pre-close svg { width: 22px; height: 22px; }
.otl-pre-body { display: grid; gap: var(--ot-space-3); padding: 0 var(--ot-space-4) calc(var(--ot-space-5) + env(safe-area-inset-bottom, 0px)); overflow-wrap: anywhere; }
.otl-pre-facts { display: grid; gap: var(--ot-space-2); padding: 0; list-style: none; }
.otl-pre-go { min-height: 44px; padding: 0; border: 0; background: none; color: var(--ot-text); font: inherit; font-weight: 600; text-align: left; cursor: pointer; }
.otl-pre-send { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); }
.ots-frame .otl-pre-send .ot-btn { margin: 0; }
.otl-pre-top { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-2) var(--ot-space-3); text-align: center; padding-top: var(--ot-space-1); }
.otl-pre-team { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-1); min-width: 0; }
.otl-pre-name { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; max-width: 100%; font-weight: 600; line-height: 1.2; }
.otl-pre-total { font-family: var(--ot-font-head); font-size: var(--ot-text-display); color: var(--ot-muted); font-variant-numeric: tabular-nums; line-height: 1; }
.otl-pre-total[data-ahead="true"] { color: var(--ot-text); font-weight: 800; }
.otl-pre-bar { grid-column: 1 / -1; height: 8px; border-radius: var(--ot-radius-sm); background: var(--ot-line-strong); overflow: hidden; }
.otl-pre-bar > span { display: block; height: 100%; background: var(--ot-accent-mark); }
.otl-pre-chance { grid-column: 1 / -1; color: var(--ot-muted); font-size: var(--ot-text-sm); }
:is(#app, .ots-frame) .otl-pre table { display: table; width: 100%; table-layout: fixed; border-collapse: collapse; }
.otl-pre caption { text-align: left; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-pre tbody :is(th, td) { padding: var(--ot-space-1) 0; border-top: 1px solid var(--ot-line); font-variant-numeric: tabular-nums; vertical-align: middle; }
.otl-pre tbody th { text-align: center; }
.otl-pre tbody td { width: 3.5em; color: var(--ot-muted); }
.otl-pre tbody td:first-child { text-align: left; }
.otl-pre tbody td:last-child { text-align: right; }
.otl-pre tbody td[data-ahead="true"] { color: var(--ot-text); font-weight: 800; }
.otl-pre-lean { position: relative; display: block; height: 6px; margin: 2px var(--ot-space-2) 0; border-radius: var(--ot-radius-sm); background: var(--ot-line); }
.otl-pre-lean > span { position: absolute; top: 0; bottom: 0; border-radius: var(--ot-radius-sm); }
.otl-pre-lean > span[data-side="mine"] { right: 50%; background: var(--ot-accent-mark); }
.otl-pre-lean > span[data-side="theirs"] { left: 50%; background: var(--ot-muted); }
.otl-pre-watch { display: grid; gap: var(--ot-space-2); }
.otl-pre-watch ul { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--ot-space-2); padding: 0; list-style: none; }
.otl-pre-watch li { position: relative; display: flex; flex-direction: column; align-items: center; gap: 2px; min-width: 0; text-align: center; font-size: var(--ot-text-sm); }
.otl-pre-who { max-width: 100%; font-weight: 600; }
.otl-pre-points { font-variant-numeric: tabular-nums; }
.otl-pre-why { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otl-pre-left { display: grid; gap: var(--ot-space-2); padding: 0; list-style: none; }
.otl-pre-left li { position: relative; display: grid; grid-template-columns: auto minmax(0, 1fr) auto; grid-template-areas: "face who points" "face why points"; column-gap: var(--ot-space-2); align-items: center; min-height: 44px; font-size: var(--ot-text-sm); }
.otl-pre-left li > :first-child { grid-area: face; }
.otl-pre-left .otl-pre-who { grid-area: who; align-self: end; }
.otl-pre-left .otl-pre-why { grid-area: why; align-self: start; }
.otl-pre-left .otl-pre-points { grid-area: points; text-align: right; }
.otl-pre-more > summary { min-height: 44px; display: flex; align-items: center; font-weight: 600; cursor: pointer; }
.otl-pre-games { display: grid; gap: var(--ot-space-2); padding: 0; list-style: none; }
.otl-pre-games li { display: grid; gap: var(--ot-space-1); padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); }
.otl-pre-games li > span { display: flex; align-items: center; gap: var(--ot-space-2); color: var(--ot-muted); font-variant-numeric: tabular-nums; }
.otl-pre-games li > span[data-ahead="true"] { color: var(--ot-text); font-weight: 700; }
.otl-pre-games .otl-pre-who { flex: 1; min-width: 0; font-weight: inherit; }
@media (forced-colors: active) { .otl-pre-bar > span, .otl-pre-lean > span { background: CanvasText; } }
@media (max-width: 699px) {
  .otl-pre { position: fixed; inset: auto 0 0; width: 100%; max-width: none; margin: 0; max-height: min(92vh, 92dvh); border: 0; border-radius: var(--ot-radius-lg) var(--ot-radius-lg) 0 0; animation: ot-sheet-in var(--ot-slow) cubic-bezier(.2,.7,.2,1); }
  .otl-pre[data-leaving] { animation: ot-sheet-out .15s ease-in forwards; }
}
`;
