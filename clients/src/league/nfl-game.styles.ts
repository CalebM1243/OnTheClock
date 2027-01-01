import { SHEET_MOTION } from "../ui/leave";

/** One NFL game over the list: from the bottom on a phone, a panel on a laptop. */
export const NFL_GAME_CSS = `${SHEET_MOTION}
.otl-nfl-open { display: flex; align-items: center; width: 100%; min-height: 44px; margin: var(--ot-space-3) 0 0; padding: 0; border: 0; background: none; color: var(--ot-text); font: inherit; font-weight: 600; cursor: pointer; }
.otl-box { box-sizing: border-box; width: min(860px, 100vw - 2 * var(--ot-space-4)); max-height: min(90vh, 90dvh); padding: 0; overflow: auto; overscroll-behavior: contain; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-lg); background: var(--ot-surface); color: var(--ot-text); font-family: var(--ot-font); }
.otl-box::backdrop { background: rgb(0 0 0 / .55); }
.otl-box[data-leaving] { animation: ot-out var(--ot-fast) ease-in forwards; }
html:has(.otl-box[open]) { overflow: hidden; }
.otl-box-head { position: sticky; top: 0; z-index: 2; display: flex; align-items: center; justify-content: space-between; padding: var(--ot-space-3) var(--ot-space-3) var(--ot-space-2) var(--ot-space-4); background: var(--ot-surface); }
.otl-box :is(h2, h3, p) { margin: 0; }
.otl-box-close { display: grid; place-items: center; width: var(--ot-control); height: var(--ot-control); padding: 0; border: 0; border-radius: 50%; background: none; color: var(--ot-text); cursor: pointer; }
.otl-box-close svg { width: 22px; height: 22px; }
.otl-box-body { display: grid; gap: var(--ot-space-3); padding: 0 var(--ot-space-4) calc(var(--ot-space-5) + env(safe-area-inset-bottom, 0px)); }
.otl-box-score { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 var(--ot-space-4); font-variant-numeric: tabular-nums; }
.otl-box-score strong { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); }
.otl-box-score span { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-box-switch { display: none; }
.otl-box-switch button { flex: 1; min-height: 44px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: none; color: var(--ot-text); font: inherit; font-weight: 600; cursor: pointer; }
.otl-box-switch button[aria-pressed="true"] { background: var(--ot-raised); border-color: var(--ot-text); }
.otl-box-clubs { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-5); align-items: start; }
.otl-box-club { display: grid; gap: var(--ot-space-3); min-width: 0; }
:is(#app, .ots-frame) .otl-box-club table { display: table; width: 100%; table-layout: fixed; border-collapse: collapse; }
.otl-box:focus { outline: none; }
.otl-box-club caption { text-align: left; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-box-club thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
.otl-box-club tbody th { text-align: left; font-weight: 600; padding: var(--ot-space-1) var(--ot-space-2) var(--ot-space-1) 0; border-top: 1px solid var(--ot-line); overflow-wrap: anywhere; }
.otl-box-club thead th:last-child { width: 4em; }
.otl-box-club tbody td { text-align: right; vertical-align: top; padding: var(--ot-space-1) 0; border-top: 1px solid var(--ot-line); font-variant-numeric: tabular-nums; font-weight: 700; }
.otl-box-club small { display: block; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 400; }
.otl-box-mark { margin-left: var(--ot-space-1); font-size: var(--ot-text-xs); color: var(--ot-muted); }
.otl-box-step { display: flex; justify-content: space-between; gap: var(--ot-space-3); }
.otl-box-step button { min-height: 44px; padding: 0; border: 0; background: none; color: var(--ot-text); font: inherit; font-weight: 600; cursor: pointer; }
.otl-box-step button:last-child { margin-left: auto; }
@media (max-width: 699px) {
  .otl-box { position: fixed; inset: auto 0 0; width: 100%; max-width: none; margin: 0; max-height: min(92vh, 92dvh); border: 0; border-radius: var(--ot-radius-lg) var(--ot-radius-lg) 0 0; animation: ot-sheet-in var(--ot-slow) cubic-bezier(.2,.7,.2,1); }
  .otl-box[data-leaving] { animation: ot-sheet-out .15s ease-in forwards; }
  .otl-box-switch { display: flex; gap: var(--ot-space-2); }
  .otl-box-clubs { grid-template-columns: minmax(0, 1fr); }
  .otl-box-club[data-shown="false"] { display: none; }
  .otl-box-club h3 { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
}
`;
