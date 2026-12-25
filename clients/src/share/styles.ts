import { SHEET_MOTION } from "../ui/leave";

/** The share sheet: a bottom sheet on a phone, a centered box on a wide screen. */
export const SHARE_STYLES = `${SHEET_MOTION}
.ots-cardshare { width: 100%; max-width: 420px; max-height: min(94vh, 94dvh); margin: auto auto 0; padding: var(--ot-space-3) var(--ot-space-4) max(var(--ot-space-5), env(safe-area-inset-bottom, 0px)); box-sizing: border-box; overflow: auto; overscroll-behavior: contain; border: 0; border-radius: var(--ot-radius-lg) var(--ot-radius-lg) 0 0; background: var(--ot-surface); color: var(--ot-text); animation: ot-sheet-in var(--ot-slow) cubic-bezier(.2,.7,.2,1); }
/* The picture gives way when there is little height, so every button stays on the screen. */
.ots-cardshare[open] { display: flex; flex-direction: column; }
.ots-cardshare > * { flex: none; }
.ots-cardshare::backdrop { background: rgb(0 0 0 / 65%); animation: ot-in var(--ot-slow) ease-out; }
.ots-cardshare[data-leaving] { animation: ot-sheet-out .15s ease-in forwards; }
.ots-cardshare[data-leaving]::backdrop { animation: ot-out .15s ease-in forwards; }
@media (max-width: 599px) { html:has(.ots-cardshare[open]) { overflow: hidden; } .ots-cardshare-head { touch-action: none; } }
@media (min-width: 600px) { .ots-cardshare { margin: auto; border-radius: var(--ot-radius-lg); animation-name: ot-in; } .ots-cardshare[data-leaving] { animation-name: ot-out; } .ots-cardshare-grab { display: none; } }
.ots-cardshare-grab { position: absolute; top: 6px; left: 50%; width: 36px; height: 4px; margin-left: -18px; border-radius: var(--ot-radius-pill); background: color-mix(in srgb, var(--ot-text) 45%, transparent); }
.ots-cardshare-head { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); }
.ots-cardshare-head h2 { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); }
.ots-cardshare img { display: block; width: auto; max-width: 100%; min-height: 150px; max-height: min(52vh, 52dvh); aspect-ratio: 4 / 5; flex: 0 1 auto; margin: var(--ot-space-3) auto; border-radius: var(--ot-radius-md); box-shadow: 0 0 0 1px var(--ot-line); }
.ots-cardshare-wait { display: grid; place-items: center; aspect-ratio: 4 / 5; max-height: min(52vh, 52dvh); margin: var(--ot-space-3) auto; color: var(--ot-muted); }
.ots-cardshare label { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--ot-space-2); min-height: 44px; }
.ots-cardshare label input { width: 24px; height: 24px; flex: none; }
.ots-cardshare select { min-height: 44px; max-width: 100%; font-size: var(--ot-text-md); }
.ots-cardshare .ot-btn { min-height: 48px; white-space: normal; }
.ots-cardshare-buttons { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); margin-top: var(--ot-space-2); }
.ots-cardshare-buttons .ot-btn { flex: 1 1 140px; }
.ots-cardshare-buttons .ots-cardshare-lead { flex-basis: 100%; }
.ots-cardshare p { margin: var(--ot-space-3) 0 0; font-size: var(--ot-text-sm); color: var(--ot-muted); text-align: center; }
/* A phone on its side: the picture beside the buttons, so both are on the screen at once. */
@media (min-width: 560px) and (max-height: 520px) {
  .ots-cardshare { max-width: 640px; padding-bottom: var(--ot-space-3); }
  .ots-cardshare:has(img) { min-height: min(94vh, 94dvh); padding-left: calc(min(80vh, 80dvh) - 16px); }
  .ots-cardshare-head { margin-bottom: var(--ot-space-2); }
  .ots-cardshare img { position: absolute; top: var(--ot-space-4); left: var(--ot-space-4); max-height: calc(min(94vh, 94dvh) - 2 * var(--ot-space-4)); margin: 0; }
}
`;
