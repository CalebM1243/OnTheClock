/**
 * How something that opened over the page goes away: the way it came. `data-leaving` starts
 * its closing movement (its own styles, with `SHEET_MOTION`), and `gone` runs
 * when that is over. Where nothing moves (a device that asks for less motion, a browser or a
 * test without animations), `gone` runs at once.
 */
export function leave(element: HTMLElement | null, gone: () => void): void {
  if (element === null) {
    gone();
    return;
  }
  // From where it is: half open still, or pulled down by a finger.
  const { transform, opacity } = getComputedStyle(element);
  element.style.setProperty("transform", transform);
  element.style.setProperty("opacity", opacity);
  element.setAttribute("data-leaving", "");
  const moving = element.getAnimations?.() ?? [];
  if (moving.length === 0) gone();
  else void Promise.allSettled(moving.map((one) => one.finished)).then(gone);
}

/** The movements, for the styles of whatever opens over a page: up from the bottom of a
 * phone (solid all along, so no page shows through), in from the side of a computer, and
 * back. The shade comes with `ot-in` (site/base.ts) and goes with `ot-out`. */
export const SHEET_MOTION = `
@keyframes ot-sheet-in { from { transform: translateY(100%); } }
@keyframes ot-sheet-out { to { transform: translateY(100%); } }
@keyframes ot-side-in { from { opacity: 0; transform: translateX(16px); } }
@keyframes ot-side-out { to { opacity: 0; transform: translateX(16px); } }
@keyframes ot-out { to { opacity: 0; } }
`;
