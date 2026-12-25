import { NARROW, PRACTICE_SIDEWAYS_CSS, WIDE } from "./sideways.styles";

/** Off the screen, still read out and still able to hold focus. */
const UNSEEN =
  "position: absolute; width: 1px; height: 1px; min-height: 0; margin: -1px; padding: 0; overflow: hidden; clip-path: inset(50%); white-space: nowrap; border: 0;";

/** The practice page's own styles (the dashboard's and the panel's come first). */
export const PRACTICE_CSS = `
#app:has(.otp-draft), #app:has(.otp-setup-wrap) { height: auto; min-height: 100dvh; }
.otp-wait { margin: auto; color: var(--ot-muted); }
.otp-setup-wrap { width: 100%; max-width: 560px; }
.otp-setup-wrap > .ots-title { margin-bottom: var(--ot-space-4); }
.otp-setup { max-width: 560px; }
/* A tablet held upright: one column, as wide as the page. */
@media (min-width: 700px) { .otp-setup-wrap, .otp-setup-wrap .otp-setup { max-width: none; } }
.otp-setup-wrap > .otd-setup { padding: var(--ot-space-4) 0 0; }
.otp-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.otp-grid > * { min-width: 0; }
.otd-setup .otp-grid label { font-size: min(var(--ot-text-sm), 6.5vw); }
.otp-grid select { width: 100%; min-width: 0; }
.otp-setup select { height: 48px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-surface); color: var(--ot-text); padding: 0 12px; font: inherit; }
.otp-setup select:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otp-modes { display: flex; align-self: stretch; }
.otd-setup .otp-modes button { flex: 1 1 auto; min-width: min-content; height: auto; min-height: 44px; padding: 0 var(--ot-space-2); border-radius: var(--ot-radius-sm); background: transparent; color: var(--ot-text-2); font-size: var(--ot-text-sm); line-height: 1.2; }
.otd-setup .otp-modes button[aria-checked="true"] { background: var(--ot-text); color: var(--ot-bg); }
.otp-modes label { position: relative; flex: 1 1 auto; min-width: 0; min-height: 44px; display: flex; align-items: center; justify-content: center; padding: 0 var(--ot-space-2); border-radius: var(--ot-radius-sm); color: var(--ot-text-2); font-size: var(--ot-text-sm); font-weight: 600; white-space: nowrap; cursor: pointer; text-align: center; box-sizing: border-box; }
.otp-modes label.otp-on { background: var(--ot-text); color: var(--ot-bg); }
.otp-modes label input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
.otp-modes label:has(input:focus-visible) { outline: 2px solid var(--ot-accent); outline-offset: 2px; }
@media (forced-colors: active) { .otp-modes label:has(input:checked) { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
.otd-setup .otp-secondary, .otp-secondary { height: 44px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-surface); color: var(--ot-text); font: inherit; font-weight: 600; cursor: pointer; padding: 0 14px; }
.otp-league { display: flex; flex-direction: column; gap: 14px; }
.otd-setup button:disabled { opacity: .55; cursor: default; }
.otp-setup .otp-about { color: var(--ot-muted); font-size: var(--ot-text-sm); line-height: 1.5; }

/* The draft: the board fills the screen's height and its lists scroll inside it, so whose
   turn it is, the search box and the button that drafts never leave the screen. */
.otp-draft { width: 100%; max-width: 1440px; display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 460px); gap: var(--ot-space-4); padding: max(12px, env(safe-area-inset-top)) max(16px, env(safe-area-inset-right)) max(12px, env(safe-area-inset-bottom)) max(16px, env(safe-area-inset-left)); box-sizing: border-box; align-items: start; }
.otp-advised { margin: 0; padding: 8px 12px 0; }
.otp-advised button { width: 100%; min-height: 52px; border-radius: var(--ot-radius-md); border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-size: var(--ot-text-md); font-weight: 700; cursor: pointer; padding: 0 14px; transition: background-color 120ms ease-out; }
.otp-advised button:hover:not([aria-disabled="true"]) { background: var(--ot-accent-hover); }
.otp-advised button[aria-disabled="true"] { background: var(--ot-raised); color: var(--ot-muted); cursor: default; }
.otp-advised button:focus-visible { outline: 2px solid var(--ot-text); outline-offset: 2px; }
/* The advice comes first in the page, for the keyboard, and stands on the right. */
.otp-board { grid-column: 1; grid-row: 1; }
.otp-advice { grid-column: 2; grid-row: 1; position: sticky; top: 12px; height: calc(100dvh - 24px); display: flex; flex-direction: column; min-height: 0; }
.otp-advice > .otc { --otc-u: var(--ot-u, 1px); overflow-y: auto; }
.otp-advice > .otc { border-radius: var(--ot-radius-lg); flex: 1 1 auto; height: auto; min-height: 0; }
.otp-advice > .otp-advised { flex: 0 0 auto; }

.otp-board { padding: 0; display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.otp-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; min-height: 44px; }
.otp-head h1 { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-title); font-weight: 700; line-height: 1.1; }
.otp-head h1:focus, .otp-status:focus { outline: none; }
.otp-sr { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
/* Whose turn it is, in one line: the panel's clock is the one amber block that shouts it. */
.otp-status { margin: 0; min-height: 48px; padding: 12px var(--ot-space-4); box-sizing: border-box; border-radius: var(--ot-radius-lg); background: var(--ot-surface); color: var(--ot-text-2); box-shadow: var(--ot-card-shadow); }
.otp-yours { background: linear-gradient(100deg, var(--ot-accent-bg), var(--ot-surface) 75%); color: var(--ot-text); box-shadow: var(--ot-lead-shadow); }
.otp-yours strong { color: var(--ot-accent-text); }
.otp-done { background: var(--ot-good-bg); color: var(--ot-good); }
/* During a draft these pages have no .ots-frame, which gives this line its height elsewhere. */
.otp-draft .ots-about > summary { display: flex; align-items: center; min-height: var(--ot-control); cursor: pointer; }
@media (forced-colors: active) { #app .otd-setup button[type="submit"], .otp-draft .otp-advised button { border: 1px solid ButtonBorder; } }
.otp-note { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otp-filters { display: flex; flex-direction: column; gap: 8px; }
.otp-filters input { height: 48px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-inset); color: var(--ot-text); padding: 0 14px; font: inherit; font-size: var(--ot-text-md); box-sizing: border-box; }
.otp-players, .otp-picks ol { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otp-players { max-height: 60dvh; overflow-y: auto; border-radius: var(--ot-radius-lg); background: var(--ot-surface); scrollbar-width: thin; scrollbar-color: var(--ot-line) transparent; box-shadow: var(--ot-card-shadow); }
.otp-players li, .otp-picks li { display: flex; align-items: center; gap: 12px; border-top: 1px solid var(--ot-line); }
.otp-players li { flex: none; min-height: 60px; padding: 8px 12px 8px var(--ot-space-4); box-sizing: border-box; }
.otp-picks li { flex-wrap: wrap; min-height: 48px; padding: 4px 8px; }
/* Large text: the name goes under the pick. */
.otp-picks .otp-name { flex-basis: calc(0.15 * var(--ot-large)); }
.otp-draft .op-lead { margin-right: 0; }
.otp-players li:first-child, .otp-picks li:first-child { border-top: 0; }
.otp-name { flex: 1; min-width: 0; display: flex; flex-direction: column; font-weight: 650; line-height: 1.3; overflow-wrap: anywhere; }
.otp-name small { font-weight: 400; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otp-name .op-pos { font-size: inherit; }
.otp-players button { height: 40px; padding: 0 16px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-btn-edge); background: var(--ot-btn); box-shadow: var(--ot-btn-shadow); color: var(--ot-text); font: inherit; font-size: var(--ot-text-sm); font-weight: 700; cursor: pointer; white-space: nowrap; }
.otp-players button:hover:not(:disabled) { background: var(--ot-text); color: var(--ot-bg); }
.otp-players button:disabled { background: transparent; color: var(--ot-faint); font-weight: 500; cursor: default; }
.otp-players button:focus-visible, .otp-secondary:focus-visible, .otp-filters input:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otp-side { display: flex; flex-direction: column; gap: var(--ot-space-4); min-width: 0; }
.otp-side:empty { display: none; }
.otp-picks { padding: 12px 8px 8px; border-radius: var(--ot-radius-lg); background: var(--ot-surface); box-shadow: var(--ot-card-shadow); }
.otp-picks h2 { margin: 0 8px 4px; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; color: var(--ot-text); }
.otp-picks[aria-label="Latest picks"] .otp-me { background: var(--ot-accent-bg); border-radius: var(--ot-radius-sm); }
@media (pointer: coarse) { .otp-players button { min-height: 44px; } }
.otp-no { min-width: 34px; color: var(--ot-muted); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otp-empty { color: var(--ot-muted); }
.otp-auction { display: flex; flex-direction: column; gap: 8px; }
.otp-money { margin: 0; color: var(--ot-text-2); }
.otp-money strong { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); color: var(--ot-text); }
.otp-block { display: flex; flex-direction: column; gap: 12px; padding: var(--ot-space-4); border-radius: var(--ot-radius-lg); background: linear-gradient(100deg, var(--ot-accent-bg), var(--ot-surface) 75%); box-shadow: var(--ot-lead-shadow); }
.otp-block p { margin: 0; }
.otp-up { display: flex; align-items: center; gap: 12px; }
.otp-up p { min-width: 0; display: flex; flex-direction: column; gap: 2px; color: var(--ot-muted); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otp-up .otp-up-label { font-weight: 700; color: var(--ot-accent-text); }
.otp-up .otp-up-name { font-size: var(--ot-text-md); font-weight: 700; line-height: 1.25; color: var(--ot-text); }
.otp-bid { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 12px; }
.otp-most { display: flex; flex-direction: column; gap: 6px; font-size: var(--ot-text-sm); font-weight: 600; color: var(--ot-text-2); }
.otp-most input { height: 48px; width: 140px; box-sizing: border-box; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-inset); color: var(--ot-text); padding: 0 14px; font: inherit; font-size: var(--ot-text-md); }
.otp-actions { display: flex; gap: 8px; }
.otp-actions .otp-secondary { height: 48px; }
.otp-actions button[type="submit"] { height: 48px; padding: 0 28px; border-radius: var(--ot-radius-md); border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
.otp-actions button[aria-disabled="true"] { opacity: .55; cursor: default; }
.otp-most input:focus-visible, .otp-actions button:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otp-who { display: flex; flex-direction: column; gap: 8px; }
.otp-restart { display: flex; flex-direction: column; gap: 12px; padding: var(--ot-space-4); margin-bottom: 12px; border-radius: var(--ot-radius-lg); background: linear-gradient(100deg, var(--ot-accent-bg), var(--ot-surface) 75%); color: var(--ot-text); box-shadow: var(--ot-lead-shadow); }
.otp-restart p { margin: 0; }
.otp-restart button { min-height: 48px; border-radius: var(--ot-radius-md); border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; padding: 0 14px; }
.otp-enter { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; align-items: center; }
.otp-enter input { height: 52px; box-sizing: border-box; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-inset); color: var(--ot-text); padding: 0 14px; font: inherit; font-size: var(--ot-text-md); min-width: 0; }
.otp-enter button { height: 52px; padding: 0 18px; border-radius: var(--ot-radius-md); border: 0; background: var(--ot-text); color: var(--ot-bg); font: inherit; font-weight: 700; cursor: pointer; }
.otp-enter button:disabled { background: var(--ot-raised); color: var(--ot-faint); cursor: default; }
.otp-enter input:focus-visible, .otp-enter button:focus-visible, .otp-restart button:focus-visible, .otp-undo button:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otp-takes { grid-column: 1 / -1; margin: 0; min-height: 22px; font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.otp-undo .otp-secondary:disabled { opacity: .55; cursor: default; }
.otp-confirm { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.otp-confirm span { flex: 1 1 100%; }
.otp-confirm button, .otp-restart .otp-quiet { min-height: 44px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-surface); color: var(--ot-text); font: inherit; font-weight: 600; cursor: pointer; padding: 0 14px; }
.otp-undo { display: flex; flex-wrap: wrap; gap: 8px; }
.otp-undo .otp-secondary { flex: 1 1 auto; width: auto; }

/* A computer: the board is as high as the screen, and the list of players takes what is left. */
@media ${WIDE} {
  .otp-board { height: calc(100dvh - 24px); overflow-y: auto; scrollbar-width: thin; scrollbar-color: var(--ot-line) transparent; }
  .otp-board > * { flex-shrink: 0; }
  .otp-board > .otp-players { flex: 1 1 auto; min-height: min(420px, 50dvh); max-height: none; }
}
/* With room to spare the team and the latest picks get their own column, on the left. */
@media (min-width: 1240px) and (min-height: 451px) {
  .otp-draft:has(.otp-side:not(:empty)) .otp-board { padding-left: 276px; position: relative; overflow-y: hidden; }
  .otp-side { position: absolute; left: 0; top: 0; width: 260px; max-height: 100%; overflow-y: auto; scrollbar-width: thin; scrollbar-color: var(--ot-line) transparent; }
}
/* The draft is over: nothing left to pick, so the picks take the board's place, beside a wider report. */
@media ${WIDE} {
  .otp-draft:has(.otp-done) { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); max-width: 1240px; }
  .otp-draft.otp-draft:has(.otp-done) .otp-board { padding-left: 0; overflow-y: auto; }
  .otp-draft:has(.otp-done) .otp-side { position: static; width: auto; max-height: none; overflow: visible; display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); align-items: start; }
}
@media ${NARROW} {
  .otp-draft { grid-template-columns: minmax(0, 1fr); padding: env(safe-area-inset-top) env(safe-area-inset-right) max(16px, env(safe-area-inset-bottom)) env(safe-area-inset-left); }
  .otp-board, .otp-advice { grid-column: 1; grid-row: auto; }
  .otp-board { padding: 0 12px; }
  .otp-advice { position: static; height: auto; display: block; }
  .otp-advice > .otc { height: 100%; max-height: 78dvh; border-radius: 0; }
  /* The title and "New draft" lead the page. They stay after the advice for the keyboard. */
  .otp-draft:has(#otp-heading) { position: relative; padding-top: calc(60px + env(safe-area-inset-top)); }
  .otp-draft:has(#otp-heading) .otp-head { position: absolute; top: env(safe-area-inset-top); left: env(safe-area-inset-left); right: env(safe-area-inset-right); z-index: 3; padding: 8px 12px; background: var(--ot-bg); }
  .otp-draft:has(#otp-heading) .otp-advice > .otc { max-height: 72dvh; }
  /* A player is up for bids: the bid goes straight under the advice, on the same screen. */
  .otp-draft.otp-draft:has(.otp-bid) .otp-advice > .otc { max-height: calc(100dvh - 204px); min-height: 380px; }
  .otp-auction:has(.otp-bid) { order: -1; }
}
/* The panel already says it, right beside: whose turn it is, the money, and on a phone who is
   up for bids. The words stay for a screen reader (and for focus, after a pick), and show
   again when the panel has lost its connection. */
.otp-draft:has(.otc-clock:not([data-behind="true"])) #otp-turn { ${UNSEEN} }
.otp-draft:has(.otc-clock:not([data-behind="true"])):has(.otc-budget) .otp-money { ${UNSEEN} }
@media ${NARROW} {
  .otp-draft:has(.otc-clock:not([data-behind="true"])):has(.otc-block) :is(.otp-up, .otp-auction > .otp-note) { ${UNSEEN} }
}
/* The panel's own short-window rule (it scrolls as one) is for the extension; here the panel sits in a box of limited height and keeps scrolling inside it. */
@media (max-height: 479px) { .otp-advice > .otc { overflow-y: hidden; } .otp-advice > .otc .otc-main, .otp-advice > .otc .otc-body, .otp-advice > .otc .otc-sheet { flex: 1 1 auto; overflow-y: auto; } }
@media (prefers-reduced-motion: reduce) { .otp-advised button { transition: none; } }
${PRACTICE_SIDEWAYS_CSS}`;
