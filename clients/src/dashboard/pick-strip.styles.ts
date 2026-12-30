import { SIDEWAYS_DRAFT } from "../site/wide";

/** The strip of picks under the live clock (`PickStrip.tsx`), and the bar along the clock's
 * foot that empties with the time. The live Draft page only. */
export const PICK_STRIP_CSS = `
.otc-clock[style*="--left"] { position: relative; }
.otc-clock[style*="--left"]::after { content: ""; position: absolute; left: 16px; right: 16px; bottom: 5px; height: 2px; border-radius: 2px; background: var(--strong-line); transform: scaleX(var(--left)); transform-origin: 0 50%; transition: transform 1s linear; pointer-events: none; }
.otc-clock[data-mode="mine"][style*="--left"]::after { height: 3px; background: currentColor; }
.otc-taken[data-strip] { visibility: visible; height: 60px; gap: 6px; padding: 0; }
.otc-taken[data-strip] .otc-taken-names { position: absolute; width: 1px; height: 1px; clip-path: inset(50%); }
.otc-taken[data-strip] .otc-taken-since { order: -1; max-width: 5.4em; line-height: 1.25; white-space: normal; }
.otd-strip { flex: 1 1 0; min-width: 0; display: flex; gap: 6px; container-type: inline-size; }
.otd-strip-taken { flex: 1 1 0; min-width: 0; height: 48px; display: flex; flex-flow: row-reverse wrap; gap: 6px; overflow: hidden; border-radius: var(--ot-radius-md); }
.otd-strip-cell { box-sizing: border-box; min-width: 0; height: 48px; padding: 0 8px; display: flex; align-items: center; gap: 8px; border-radius: var(--ot-radius-md); background: var(--raised); color: var(--text); }
.otd-strip-taken > .otd-strip-cell { flex: 1 1 calc(44px + 84 * var(--otc-u)); background: color-mix(in srgb, var(--pos) 26%, var(--bg)); }
.otd-strip-taken > [data-mine] { box-shadow: inset 0 0 0 2px var(--accent-mark); }
.otd-strip-words { min-width: 0; display: flex; flex-direction: column; font-size: var(--ot-text-xs); line-height: 1.3; }
.otd-strip-words > * { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--soft); }
.otd-strip-words > b { font-size: var(--ot-text-sm); font-weight: 650; color: var(--text); }
.otd-strip-words i { font-style: normal; font-weight: 700; color: color-mix(in srgb, var(--pos) 50%, var(--text)); }
.otd-strip-now { flex: 0 0 calc(24px + 64 * var(--otc-u)); box-shadow: inset 0 0 0 1px var(--strong-line); }
.otd-strip-after { display: none; }
.otd-strip-next { flex: 0 0 calc(20px + 60 * var(--otc-u)); background: transparent; box-shadow: inset 0 0 0 1px var(--line-soft); }
.otd-strip-next b { font-weight: 600; color: var(--soft); }
.otd-strip-next[data-mine] { background: var(--accent-bg); box-shadow: inset 0 0 0 1px var(--accent-mark); }
.otd-strip-next[data-mine] b { color: var(--accent-text); }
@container (min-width: 34em) { .otd-strip-after { display: flex; gap: 6px; } .otd-strip-next:nth-child(n + 2) { display: none; } }
@container (min-width: 60em) { .otd-strip-next:nth-child(n + 2) { display: flex; } }
@media ${SIDEWAYS_DRAFT} {
  .otc-taken[data-strip] { height: 40px; }
  .otc-taken[data-strip] .otc-taken-names { position: static; width: auto; height: auto; clip-path: none; }
  .otc-taken[data-strip] .otc-taken-since { order: 0; max-width: none; white-space: nowrap; }
  .otd-strip { display: none; }
}
@media (forced-colors: active) { .otd-strip-cell { border: 1px solid CanvasText; } }
`;
