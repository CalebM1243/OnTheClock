import { SHEET_MOTION } from "../ui/leave";

/** The preview over This week: from the bottom on a phone, a panel on a laptop. */
export const PREVIEW_CSS = `${SHEET_MOTION}
.otl-pre { box-sizing: border-box; width: min(620px, 100vw - 2 * var(--ot-space-4)); max-height: min(90vh, 90dvh); padding: 0; overflow: auto; overscroll-behavior: contain; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-lg); background: var(--ot-surface); color: var(--ot-text); font-family: var(--ot-font); }
.otl-pre:focus { outline: none; }
.otl-pre::backdrop { background: rgb(0 0 0 / .55); }
.otl-pre[data-leaving] { animation: ot-out var(--ot-fast) ease-in forwards; }
html:has(.otl-pre[open]) { overflow: hidden; }
.otl-pre :is(h2, h3, p, ul) { margin: 0; }
.otl-pre-head { position: sticky; top: 0; z-index: 1; display: flex; align-items: center; justify-content: space-between; padding: var(--ot-space-3) var(--ot-space-3) var(--ot-space-2) var(--ot-space-4); background: var(--ot-surface); }
.otl-pre-close { display: grid; place-items: center; width: var(--ot-control); height: var(--ot-control); padding: 0; border: 0; border-radius: 50%; background: none; color: var(--ot-text); cursor: pointer; }
.otl-pre-close svg { width: 22px; height: 22px; }
.otl-pre-body { display: grid; gap: var(--ot-space-3); padding: 0 var(--ot-space-4) calc(var(--ot-space-5) + env(safe-area-inset-bottom, 0px)); overflow-wrap: anywhere; }
.otl-pre-facts { display: grid; gap: var(--ot-space-2); padding: 0; list-style: none; }
.otl-pre-go { min-height: 44px; padding: 0; border: 0; background: none; color: var(--ot-text); font: inherit; font-weight: 600; text-align: left; cursor: pointer; }
.otl-pre-send { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); }
.ots-frame .otl-pre-send .ot-btn { margin: 0; }
:is(#app, .ots-frame) .otl-pre table { display: table; width: 100%; table-layout: fixed; border-collapse: collapse; }
.otl-pre caption { text-align: left; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; }
.ots-frame .otl-pre thead th { font-size: var(--ot-text-sm); font-weight: 600; letter-spacing: 0; text-transform: none; white-space: normal; overflow-wrap: anywhere; text-align: right; vertical-align: bottom; padding: var(--ot-space-1) 0 var(--ot-space-1) var(--ot-space-2); }
.ots-frame .otl-pre thead th:first-child { width: 5em; padding-left: 0; text-align: left; }
.otl-pre tbody :is(th, td) { padding: var(--ot-space-1) 0; border-top: 1px solid var(--ot-line); font-variant-numeric: tabular-nums; }
.otl-pre tbody th { text-align: left; font-weight: 600; }
.otl-pre tbody td { text-align: right; color: var(--ot-muted); }
.otl-pre tbody td[data-ahead="true"] { color: var(--ot-text); font-weight: 700; }
@media (max-width: 699px) {
  .otl-pre { position: fixed; inset: auto 0 0; width: 100%; max-width: none; margin: 0; max-height: min(92vh, 92dvh); border: 0; border-radius: var(--ot-radius-lg) var(--ot-radius-lg) 0 0; animation: ot-sheet-in var(--ot-slow) cubic-bezier(.2,.7,.2,1); }
  .otl-pre[data-leaving] { animation: ot-sheet-out .15s ease-in forwards; }
}
`;
