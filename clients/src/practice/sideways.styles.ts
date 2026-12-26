/** A practice draft on a phone held sideways (#1513): the panel, laid out as on the draft page
 * (dashboard/sideways.styles.ts), takes the whole screen. The button that drafts the advised
 * player stands in its top row, and the page's own buttons share the line of the tabs. */
import { SIDEWAYS_DRAFT } from "../site/wide";

/** The panel over the board, or beside it. A phone on its side is as short as it is wide. */
export const NARROW = "(max-width: 860px), (max-height: 450px)";
export const WIDE = "(min-width: 861px) and (min-height: 451px)";

/** The draft is on and the advice is showing. */
const PAGE =
  "#app .otp-draft:has(> .otp-advice:not([hidden]) > .otc):not(:has(.otp-finish, .otp-done))";
/** The person's own turn, with the button beside the clock. The button keeps the amber fill, as
 * the thing to press; the clock is a card with an amber edge, as while reconnecting. An outline,
 * because a contrast theme drops shadows. */
const TURN = `${PAGE} > .otp-advice:has(> .otp-advised) > .otc > .otc-clock[data-mode="mine"]`;
/** As wide as the button and the space beside it. */
const BUTTON = "min(200px, 28vw)";

export const PRACTICE_SIDEWAYS_CSS = `
@media ${SIDEWAYS_DRAFT} {
  ${PAGE} { position: relative; padding-top: env(safe-area-inset-top); }
  ${PAGE} > .otp-advice { position: relative; top: 0; height: calc(100dvh - env(safe-area-inset-top) - env(safe-area-inset-bottom)); min-height: 0; }
  ${PAGE} > .otp-advice > .otc { max-height: none; }
  ${PAGE} > .otp-advice > .otp-advised { position: absolute; top: 6px; right: 184px; width: ${BUTTON}; margin: 0; padding: 0; }
  ${PAGE} > .otp-advice > .otp-advised button { width: 100%; height: 44px; min-height: 0; padding: 0 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  ${PAGE} > .otp-advice:has(> .otp-advised) > .otc > .otc-clock { margin-right: calc(${BUTTON} + 8px); }
  ${TURN} { background: var(--accent-bg); color: var(--text); animation: none; outline: 2px solid var(--accent-mark); outline-offset: -2px; }
  ${TURN} :is(.otc-clock-sub, .otc-clock-time, .otc-clock-money span, .otc-tell summary) { background: none; color: inherit; }
  ${TURN} .otc-clock-time[data-low="true"] { color: var(--low); }
  ${PAGE} > .otp-advice > .otc > .otc-clock { margin-left: 4px; }
  ${PAGE} > .otp-advice > .otc > .otc-foot { width: 164px; }
  ${PAGE} .otp-head { position: absolute; z-index: 3; top: calc(56px + env(safe-area-inset-top)); left: auto; right: calc(12px + env(safe-area-inset-right)); max-width: 36vw; min-height: 0; padding: 0; }
  ${PAGE} .otp-head h1 { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  ${PAGE} .otp-head button { height: 36px; min-height: 0; font-size: min(var(--ot-text-base), 2.4vw); }
  ${PAGE} .otp-head:has(.otp-confirm) { max-width: min(420px, 60vw); padding: 12px; border-radius: var(--ot-radius-md); background: var(--ot-raised); border: 1px solid var(--ot-line-strong); }
}
`;
