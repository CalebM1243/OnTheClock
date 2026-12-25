/** The list of leagues over the page (LeagueSheet.tsx): its script brings these with it. */
import { SHEET_MOTION } from "../ui/leave";

export const LEAGUE_SHEET_CSS = `${SHEET_MOTION}
/* From the bottom on a phone, under "Switch league" on a laptop, in the page's measures so it stays with the button. */
.otl-sheet { position: absolute; inset: var(--at-top) var(--at-right) auto auto; box-sizing: border-box; width: 400px; max-width: calc(100vw - 2 * var(--ot-space-3)); height: fit-content; max-height: var(--at-room); margin: 0; padding: 0; overflow: auto; overscroll-behavior: contain; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-lg); background: var(--ot-surface); box-shadow: 0 12px 40px rgb(0 0 0 / .35); color: var(--ot-text); animation: otl-rise var(--ot-fast) ease-out; }
.otl-sheet[data-leaving] { animation: ot-out var(--ot-fast) ease-in forwards; }
.otl-sheet::backdrop { background: transparent; }
.otl-sheet-body { padding: var(--ot-space-4); }
/* While the list is on its way it keeps the room the list will take: rows and "Add a league". */
.otl-sheet .ots-loading { height: calc(var(--leagues) * 65 * var(--ot-u) + 55 * var(--ot-u)); overflow: hidden; }
.otl-sheet .ots-skel-rows { padding: 0; border: 0; background: none; box-shadow: none; }
.otl-sheet-head { display: none; }
@keyframes otl-rise { from { opacity: 0; transform: translateY(8px); } }
@media (max-width: 699px) {
  html:has(.otl-sheet[open]) { overflow: hidden; }
  .otl-sheet { position: fixed; inset: auto 0 0; width: 100%; max-width: none; max-height: min(88vh, 88dvh); border: 0; border-radius: var(--ot-radius-lg) var(--ot-radius-lg) 0 0; box-shadow: none; animation: ot-sheet-in var(--ot-slow) cubic-bezier(.2,.7,.2,1); }
  .otl-sheet[data-leaving] { animation: ot-sheet-out .15s ease-in forwards; }
  .otl-sheet[data-leaving]::backdrop { animation: ot-out .15s ease-in forwards; }
  .otl-sheet::backdrop { background: rgb(0 0 0 / .55); animation: ot-in var(--ot-slow) ease-out; }
  .otl-sheet-head { position: sticky; top: 0; z-index: 1; display: flex; align-items: center; justify-content: space-between; padding: var(--ot-space-4) var(--ot-space-3) 0 var(--ot-space-4); background: var(--ot-surface); touch-action: none; }
  .otl-sheet-body { padding-top: var(--ot-space-2); padding-bottom: calc(var(--ot-space-5) + env(safe-area-inset-bottom, 0px)); }
}
.otl-sheet-head h2 { margin: 0; }
.ots-frame .otl-sheet-close { display: grid; place-items: center; width: var(--ot-control); height: var(--ot-control); padding: 0; border: 0; border-radius: 50%; background: none; box-shadow: none; color: var(--ot-text); cursor: pointer; }
.otl-sheet-close svg { width: 22px; height: 22px; }
.otl-sheet:focus { outline: none; }
.otl-sheet-grab { position: absolute; top: 8px; left: 50%; width: 36px; height: 4px; margin-left: -18px; border-radius: var(--ot-radius-pill); background: color-mix(in srgb, var(--ot-text) 45%, transparent); }
@media (forced-colors: active) { .otl-sheet { border: 1px solid CanvasText; } }
`;
