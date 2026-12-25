/** The share sheet: a bottom sheet on a phone, a centered box on a wide screen. Measured by
 * the height in view (dvh): under Safari's bars vh is taller, and Close would be cut off. */
export const SHARE_STYLES = `
.ots-cardshare { width: 100%; max-width: 420px; max-height: min(94vh, 94dvh); margin: auto auto 0; padding: var(--ot-space-3) var(--ot-space-4) max(var(--ot-space-5), env(safe-area-inset-bottom, 0px)); box-sizing: border-box; overflow: auto; border: 0; border-radius: var(--ot-radius-lg) var(--ot-radius-lg) 0 0; background: var(--ot-surface); color: var(--ot-text); }
/* The picture gives way when there is little height, so every button stays on the screen. */
.ots-cardshare[open] { display: flex; flex-direction: column; }
.ots-cardshare > * { flex: none; }
.ots-cardshare::backdrop { background: rgb(0 0 0 / 65%); }
@media (min-width: 600px) { .ots-cardshare { margin: auto; border-radius: var(--ot-radius-lg); } }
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
