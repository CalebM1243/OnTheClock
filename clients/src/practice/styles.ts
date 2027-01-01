import { TWO_FROM } from "../site/wide";
import { NARROW, PRACTICE_SIDEWAYS_CSS, WIDE } from "./sideways.styles";

/** Off the screen, still read out and still able to hold focus. */
const UNSEEN =
  "position: absolute; width: 1px; height: 1px; min-height: 0; margin: -1px; padding: 0; overflow: hidden; clip-path: inset(50%); white-space: nowrap; border: 0;";

/** The practice page's own styles (the dashboard's and the panel's come first). */
export const PRACTICE_CSS = `
#app:has(.otp-draft), #app:has(.otp-setup-wrap) { height: auto; min-height: 100dvh; }
.otp-wait { margin: auto; color: var(--ot-muted); }
.otp-setup-wrap { width: 100%; max-width: 560px; }
.otp-beside > .otp-spot { display: none; }
@media ${TWO_FROM} {
  /* The form, and what the chosen spot gives you beside it. */
  .otp-setup-wrap { max-width: none; display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); column-gap: 56px; align-content: start; }
  .otp-setup-wrap > * { grid-column: 1; min-width: 0; }
  .otp-setup-wrap > .otp-beside { grid-area: 1 / 2 / span 20; align-self: start; display: flex; flex-direction: column; }
  .otp-beside > .otp-spot { display: block; order: -1; }
  .otp-spot p { color: var(--ot-text-2); margin: var(--ot-space-1) 0 var(--ot-space-4); }
  .otp-spot-grid { display: grid; gap: 4px; }
  .otp-spot-grid span { display: grid; place-items: center; height: 40px; border-radius: var(--ot-radius-sm); background: var(--ot-inset); color: var(--ot-muted); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
  .otp-spot-grid div { display: grid; gap: 4px; } .otp-spot-grid[data-choose] div { cursor: pointer; } .otp-spot-grid[data-choose] div:hover span:not([data-yours="true"]) { box-shadow: inset 0 0 0 1px var(--ot-line-strong); }
  .otp-spot-grid [data-yours="true"] { background: var(--ot-accent-bg); box-shadow: inset 0 0 0 2px var(--ot-accent-mark); color: var(--ot-text); font-weight: 700; }
  .otp-setup-wrap .otp-setup { max-width: none; }
}
.otp-setup-wrap > .ots-title { margin-bottom: var(--ot-space-4); }
.otp-setup { max-width: 560px; }
/* A tablet held upright: one column, as wide as the page. */
@media (min-width: 700px) { .otp-setup-wrap, .otp-setup-wrap .otp-setup { max-width: none; } }
.otp-setup-wrap > .otd-setup { padding: var(--ot-space-4) 0 0; }
.ots-drafts-only { margin-top: var(--ot-space-2); }
.otp-setup select { height: 48px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-surface); color: var(--ot-text); padding: 0 12px; font: inherit; }
.otp-time { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, calc(150 * var(--ot-u, 1px))), 1fr)); gap: var(--ot-space-2) var(--ot-space-3); } .otp-time select { width: 100%; }
/* The draft spot: a button a team (SpotButtons.tsx). The chosen one is filled, not amber: Start is. */
.otp-from { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); }
.otp-picked-for { margin: 0; padding: 0 var(--ot-space-3); }
.otp-from label { display: flex; flex-direction: column; gap: var(--ot-space-1); flex: 1 1 140px; font-size: var(--ot-text-sm); font-weight: 600; color: var(--ot-text-2); }
.otp-spots { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-2); }
.otp-spots-label { font-size: var(--ot-text-sm); font-weight: 600; color: var(--ot-text-2); }
.otp-spots-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(max(44px, calc((100% - (var(--per) - 1) * 8px) / var(--per) - 0.1px)), 1fr)); gap: 8px; }
.otp-spots label { position: relative; min-width: 0; min-height: 44px; box-sizing: border-box; display: flex; flex-direction: column; align-items: center; justify-content: center; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-surface); color: var(--ot-text); font-weight: 600; line-height: 1.1; text-align: center; cursor: pointer; font-variant-numeric: tabular-nums; }
.otp-spots label:has(input:disabled) { border-color: transparent; background: none; color: var(--ot-muted); cursor: default; } .otp-spots input:disabled { cursor: default; }
.otp-spots label small { font-size: var(--ot-text-xs); font-weight: 500; color: var(--ot-text-2); }
.otp-spots label[data-yours]::after { content: ""; position: absolute; top: 5px; right: 5px; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.otp-spots label:has(input:checked) { background: var(--ot-text); border-color: var(--ot-text); color: var(--ot-bg); }
.otp-spots label:has(input:checked) small { color: var(--ot-bg); }
.otp-spots input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
.otp-spots label:has(input:focus-visible) { outline: 2px solid var(--ot-accent-mark); outline-offset: 2px; }
.otp-spots-picks { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-base); font-variant-numeric: tabular-nums; }
/* A small phone: the card closes up, so Start stays on the first screen. */
@media (max-width: 480px) and (max-height: 700px) { .otp-setup .otp-go { gap: var(--ot-space-2); } .otp-spots { gap: 6px; }
  /* With the team list on the card too, the line that repeats it and the league bar is only
     read out, and the list stands beside its words. */
  .otp-setup .otp-go:has([data-choose="team"]) .otp-go-line { ${UNSEEN} }
  .otp-setup .otp-go [data-choose] label { grid-template-columns: auto minmax(0, 1fr); align-items: center; gap: var(--ot-space-2); } }
@media (forced-colors: active) { .otp-spots label:has(input:checked) { forced-color-adjust: none; background: Highlight; border-color: Highlight; color: HighlightText; } .otp-spots label:has(input:checked) small { color: HighlightText; } .otp-spots label[data-yours]::after { background: CanvasText; } }
.otp-go { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); } .otp-go button[type="submit"] { height: auto; min-height: 50px; padding-block: var(--ot-space-2); white-space: normal; } .otp-go h2 { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); }
.otp-change > summary { min-height: 44px; display: flex; align-items: center; padding: 0 12px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); font-weight: 600; cursor: pointer; } .otp-change > :not(summary) { margin-top: var(--ot-space-3); }
.otp-kept { display: grid; gap: var(--ot-space-1); } .otp-setup .otp-kept :is(summary, label) { display: flex; flex-direction: row; justify-content: flex-start; align-items: center; gap: var(--ot-space-2); min-height: 44px; cursor: pointer; } .otp-kept summary { font-weight: 700; color: var(--ot-link); } .otp-kept ul { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-2); } .otp-kept li { display: grid; grid-template-columns: 2.4em minmax(0, 1fr) auto; column-gap: var(--ot-space-2); align-items: center; } .otp-kept li > .otc-pos { grid-area: 1 / 1 / 3; } .otp-kept li > b { grid-area: 1 / 2; } .otp-kept li > span:not(.otc-pos) { grid-area: 2 / 2; color: var(--ot-muted); } .otp-kept li > button { grid-area: 1 / 3 / 3; }
.otp-setup .otp-kept button { height: auto; min-height: 44px; min-width: 44px; padding: 0 var(--ot-space-3); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-surface); color: var(--ot-text); font: inherit; cursor: pointer; }
.otp-kept-add { display: grid; gap: var(--ot-space-2); margin: var(--ot-space-3) 0 0; padding: var(--ot-space-3); border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); min-width: 0; } .otp-setup .otp-kept .otp-kept-pick { display: grid; gap: var(--ot-space-1); } .otp-setup .otp-kept-add :is(select, input) { width: 100%; max-width: none; min-width: 0; min-height: 44px; box-sizing: border-box; } .otp-kept-add ul:empty { display: none; } .otp-kept-add li { display: block; } .otp-setup .otp-kept .otp-kept-add li button { width: 100%; text-align: left; }
.otp-change select, .otp-go [data-choose] select { width: 100% } .otp-setup select[aria-invalid="true"] { border-color: var(--ot-bad); } .otp-go [data-choose] label { display: grid; gap: var(--ot-space-1); } .otp-go [data-choose] .otd-problem { margin: var(--ot-space-2) 0 0; color: var(--ot-bad); font-weight: 600; }
.otp-setup select:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otp-modes { display: flex; align-self: stretch; }
.otp-modes label { position: relative; flex: 1 1 auto; min-width: 0; min-height: 44px; display: flex; align-items: center; justify-content: center; padding: 0 var(--ot-space-2); border-radius: var(--ot-radius-sm); color: var(--ot-text-2); font-size: var(--ot-text-sm); font-weight: 600; white-space: nowrap; cursor: pointer; text-align: center; box-sizing: border-box; }
/* During a draft these pages have no .ots-frame, which gives this line its height elsewhere. */
.otp-draft .ots-about > summary { display: flex; align-items: center; min-height: var(--ot-control); cursor: pointer; }
@media (forced-colors: active) { #app .otd-setup button[type="submit"], .otp-draft .otp-advised button { border: 1px solid ButtonBorder; } }
.otp-modes label.otp-on { background: var(--ot-text); color: var(--ot-bg); }
.otp-modes label input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
.otp-modes label:has(input:focus-visible) { outline: 2px solid var(--ot-accent-mark); outline-offset: 2px; }
.otd-setup .otp-secondary, .otp-secondary { height: 44px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-surface); color: var(--ot-text); font: inherit; font-weight: 600; cursor: pointer; padding: 0 14px; }
.otd-setup button:disabled { opacity: .55; cursor: default; }

/* The draft: the board fills the screen's height and its lists scroll inside it, so whose
   turn it is, the search box and the button that drafts never leave the screen. */
.otp-draft { width: 100%; max-width: 1440px; margin-inline: auto; display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 460px); gap: var(--ot-space-4); padding: max(12px, env(safe-area-inset-top)) max(16px, env(safe-area-inset-right)) max(12px, env(safe-area-inset-bottom)) max(16px, env(safe-area-inset-left)); box-sizing: border-box; align-items: start; }
.otp-advised { margin: 0; padding: 8px 12px 0; animation: ot-in 120ms ease-out; }
.otp-advised button { width: 100%; min-height: 52px; border-radius: var(--ot-radius-md); border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-size: var(--ot-text-md); font-weight: 700; cursor: pointer; padding: 0 14px; transition: background-color 120ms ease-out; }
.otp-advised button:hover:not([aria-disabled="true"]) { background: var(--ot-accent-hover); }
.otp-advised button[aria-disabled="true"] { background: var(--ot-raised); color: var(--ot-muted); cursor: default; }
.otp-advised button:focus-visible { outline: 2px solid var(--ot-text); outline-offset: 2px; }
.otp-board { grid-column: 1; grid-row: 1; }
.otp-top { padding-bottom: 0; }
.otp-next { flex: 1 1 100%; display: flex; align-items: center; min-height: 52px; padding: 8px 12px; border-radius: var(--ot-radius-md); background: var(--ot-inset); color: var(--ot-text); text-decoration: none; }
.otp-next span { display: grid; flex: 1; }
.otp-beside > .otp-next { flex: none; margin-top: var(--ot-space-3); }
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
.otp-note { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-base); }
.otp-filters { display: flex; flex-direction: column; gap: 8px; }
/* One line, scrolled sideways on a narrow phone, as the Board's positions are. */
.otp-filters div { flex-wrap: nowrap; overflow-x: auto; } .otp-filters button { flex: none; }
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
.otp-go .otd-problem { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2) var(--ot-space-3); }
.otp-players button:not(.ot-tap, .otc-star) { height: 40px; padding: 0 16px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-btn-edge); background: var(--ot-btn); box-shadow: var(--ot-btn-shadow); color: var(--ot-text); font: inherit; font-size: var(--ot-text-sm); font-weight: 700; cursor: pointer; white-space: nowrap; }
.otp-players button:not(.ot-tap, .otc-star):hover:not(:disabled) { background: var(--ot-text); color: var(--ot-bg); }
.otp-players button:not(.ot-tap, .otc-star):disabled { background: transparent; border-color: var(--ot-line); box-shadow: none; color: var(--ot-faint); font-weight: 500; cursor: default; }
.otp-players button:focus-visible, .otp-secondary:focus-visible, .otp-filters input:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otp-side { display: flex; flex-direction: column; gap: var(--ot-space-4); min-width: 0; }
.otp-side:empty { display: none; }
.otp-picks { padding: 12px 8px 8px; border-radius: var(--ot-radius-lg); background: var(--ot-surface); box-shadow: var(--ot-card-shadow); }
.otp-picks h2 { margin: 0 8px 4px; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; color: var(--ot-text); }
.otp-picks:not([aria-label="Your team"]) .otp-me { background: var(--ot-accent-bg); border-radius: var(--ot-radius-sm); }
@media (pointer: coarse) { .otp-players button:not(.ot-tap, .otc-star) { min-height: 44px; } }
/* A wide list says more beside each name (practice/Wide.tsx); a narrow one has the bye on
   the name's second line. */
.otp-wide { display: contents; }
.otp-head-row, .otp-players .otp-bye, .otp-players .otp-there, .otp-players .otc-star { display: none; }
@media (min-width: 1100px) {
  .otp-bye-line { display: none; }
  .otp-head-row { display: flex; flex: none; align-items: flex-end; gap: 12px; padding: 0 12px 0 var(--ot-space-4); overflow: hidden; scrollbar-gutter: stable; color: var(--ot-muted); font-size: var(--ot-text-sm); margin-bottom: -6px; }
  .otp-head-name { flex: 1; min-width: 0; }
  .otp-head-star { flex: none; width: 36px; }
  .otp-head-act { flex: none; width: 76px; }
  .otp-wide .otp-players { scrollbar-gutter: stable; }
  .otp-head-row .otp-bye, .otp-players .otp-bye { display: block; flex: none; width: 32px; text-align: right; }
  .otp-head-row .otp-there, .otp-players .otp-there { display: flex; flex-direction: column; align-items: flex-end; flex: none; width: 92px; text-align: right; }
  .otp-players .otp-there { font-weight: 700; }
  .otp-there[data-level="high"] { color: var(--ot-good); }
  .otp-there[data-level="mid"] { color: var(--ot-accent-text); }
  .otp-there[data-level="low"] { color: var(--ot-bad); }
  .otp-there[data-stale] { opacity: .45; }
  .otp-bar { display: block; width: 100%; height: 3px; border-radius: var(--ot-radius-sm); background: var(--ot-line); overflow: hidden; }
  .otp-bar i { display: block; height: 100%; background: currentColor; }
  .otp-players .otc-star { display: grid; width: 36px; height: 40px; color: var(--ot-muted); border-radius: var(--ot-radius-md); }
  .otp-players .otc-star svg { width: 20px; height: 20px; }
  .otp-players .otc-star[aria-pressed="true"] { color: var(--ot-accent-text); }
  .otp-players .otc-star[data-failed="true"] { color: var(--ot-bad); }
  .otp-players .otc-star:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 1px; }
  .otp-players button:not(.ot-tap, .otc-star) { flex: none; width: 76px; padding: 0; }
}
.otp-no { min-width: 34px; color: var(--ot-muted); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otp-empty { color: var(--ot-muted); }
/* The bid stands under the panel's answer, where a snake draft has its Draft button. */
.otp-auction { flex: 0 0 auto; display: flex; flex-direction: column; gap: 8px; padding: 8px 12px 0; }
.otp-money { margin: 0; color: var(--ot-text-2); }
.otp-money strong { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); color: var(--ot-text); }
.otp-block { display: flex; flex-direction: column; gap: 12px; }
.otp-block p { margin: 0; }
.otp-up { display: flex; align-items: center; gap: 12px; }
.otp-up p { min-width: 0; display: flex; flex-direction: column; gap: 2px; color: var(--ot-muted); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otp-up .otp-up-label { font-weight: 700; color: var(--ot-accent-text); }
.otp-up .otp-up-name { font-size: var(--ot-text-md); font-weight: 700; line-height: 1.25; color: var(--ot-text); }
/* One row that never changes shape: Pass stays under the same finger from player to player. */
.otp-bid { display: flex; align-items: flex-end; gap: 8px; }
.otp-bid .otp-most { flex: 0 0 124px; white-space: nowrap; }
.otp-bid .otp-most input { width: 100%; padding: 0 10px; }
.otp-putup { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 12px; padding: var(--ot-space-4); border-radius: var(--ot-radius-lg); background: linear-gradient(100deg, var(--ot-accent-bg), var(--ot-surface) 75%); box-shadow: var(--ot-lead-shadow); }
.otp-putup p { flex: 1 1 240px; margin: 0; line-height: 1.4; }
.otp-putup strong { color: var(--ot-accent-text); }
.otp-most { display: flex; flex-direction: column; gap: 6px; font-size: var(--ot-text-sm); font-weight: 600; color: var(--ot-text-2); }
.otp-most input { height: 48px; width: 140px; box-sizing: border-box; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-inset); color: var(--ot-text); padding: 0 14px; font: inherit; font-size: var(--ot-text-md); }
.otp-actions { flex: 1 1 0; min-width: 0; display: flex; gap: 8px; }
.otp-actions .otp-secondary { height: 48px; }
.otp-actions .otp-secondary { flex: 0 0 76px; padding: 0; }
.otp-actions button[type="submit"] { flex: 1 1 0; min-width: 0; height: 48px; padding: 0 8px; white-space: nowrap; border-radius: var(--ot-radius-md); border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
.otp-actions[data-pass="true"] .otp-secondary { border-color: transparent; background: var(--ot-accent); color: var(--ot-accent-ink); font-weight: 700; }
.otp-actions[data-pass="true"] button[type="submit"] { border: 1px solid var(--ot-line-strong); background: var(--ot-surface); color: var(--ot-text); }
.otp-actions button:is(:disabled, [aria-disabled="true"]) { opacity: .55; cursor: default; }
/* The smallest phones: the amount on the button is never cut off. */
@media (max-width: 379px) { .otp-bid .otp-most { flex-basis: 96px; min-width: 0; } .otp-bid .otp-most input { padding: 0 8px; } .otp-actions .otp-secondary { flex-basis: 56px; } .otp-actions button[type="submit"] { padding: 0 4px; } }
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
.otp-takes { grid-column: 1 / -1; margin: 0; min-height: 22px; font-size: var(--ot-text-base); color: var(--ot-text-2); }
.otp-undo .otp-secondary:disabled { opacity: .55; cursor: default; }
.otp-matches, .otp-teams, .otp-sales ul { list-style: none; margin: 0; padding: 0; display: grid; gap: 6px; }
.otp-teams { grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); }
.otp-matches button, .otp-teams button, .otp-sold button, .otp-sales button { min-height: 44px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-surface); color: var(--ot-text); font: inherit; cursor: pointer; padding: 6px 12px; }
.otp-matches button { width: 100%; text-align: left; }
.otp-teams button { width: 100%; height: 100%; display: flex; flex-direction: column; text-align: left; font-size: var(--ot-text-base); }
.otp-teams button:disabled { cursor: default; }
.otp-teams button[aria-pressed="true"] { border: 2px solid var(--ot-link); }
.otp-team-name { font-weight: 700; overflow-wrap: anywhere; }
.otp-sold { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr); gap: 8px; }
.otp-sold p, .otp-sold-buttons { grid-column: 1 / -1; margin: 0; }
.otp-sold-said { font-weight: 700; }
.otp-sold-buttons { display: flex; gap: 8px; }
.otp-sold button[type="submit"] { flex: 1; border: 0; background: var(--ot-text); color: var(--ot-bg); font-weight: 700; }
.otp-field { display: grid; gap: 4px; font-size: var(--ot-text-base); }
.otp-field input { width: 100%; height: 52px; box-sizing: border-box; min-width: 0; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-inset); color: var(--ot-text); padding: 0 14px; font: inherit; font-size: var(--ot-text-md); }
.otp-sales h2 { font-size: var(--ot-text-md); margin: 0 0 6px; }
.otp-sales li { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.otp-matches button:focus-visible, .otp-teams button:focus-visible, .otp-sold button:focus-visible, .otp-sales button:focus-visible, .otp-field input:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otp-confirm { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.otp-confirm span { flex: 1 1 100%; }
.otp-confirm button, .otp-restart .otp-quiet { min-height: 44px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-surface); color: var(--ot-text); font: inherit; font-weight: 600; cursor: pointer; padding: 0 14px; }
.otp-undo { display: flex; flex-wrap: wrap; gap: 8px; }
.otp-paste summary { min-height: 44px; display: list-item; line-height: 44px; color: var(--ot-link); font-weight: 600; cursor: pointer; }
.otp-paste > div { display: flex; flex-direction: column; gap: 8px; }
.otp-paste textarea { min-height: 120px; box-sizing: border-box; width: 100%; resize: vertical; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-inset); color: var(--ot-text); padding: 10px 14px; font: inherit; font-size: var(--ot-text-md); }
.otp-paste ol { list-style: none; margin: 0; padding: 0; max-height: 50dvh; overflow-y: auto; border-radius: var(--ot-radius-lg); background: var(--ot-surface); }
.otp-paste li { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; padding: 8px var(--ot-space-4); border-top: 1px solid var(--ot-line); color: var(--ot-text); }
.otp-paste li small { color: var(--ot-muted); } .otp-paste li q { flex: 1 1 100%; color: var(--ot-muted); overflow-wrap: anywhere; }
.otp-paste button, .otp-paste label { min-height: 44px; } .otp-paste button:disabled { opacity: .55; cursor: default; } .otp-paste button[aria-pressed="true"] { border-color: var(--ot-accent); }
.otp-paste label { display: flex; align-items: center; gap: 8px; color: var(--ot-text-2); }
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
  /* One height whether the button under the panel is there or not: it comes when the turn
     does, and the list below must not move under a finger about to tap in it. */
  .otp-advice { position: static; height: 78dvh; }
  .otp-advice > .otc { border-radius: 0; }
  /* The title and "New draft" lead the page. They stay after the advice for the keyboard. */
  .otp-draft:has(#otp-heading) { position: relative; padding-top: calc(60px + env(safe-area-inset-top)); }
  .otp-draft:has(#otp-heading) .otp-head { position: absolute; top: env(safe-area-inset-top); left: env(safe-area-inset-left); right: env(safe-area-inset-right); z-index: 3; padding: 8px 12px; background: var(--ot-bg); }
  /* The advice takes the whole screen under the title, so the best pick's reasons and the
     button that drafts are both in sight. */
  .otp-draft:has(#otp-heading) .otp-advice { height: calc(100dvh - 60px - env(safe-area-inset-top) - env(safe-area-inset-bottom)); min-height: 440px; }
  /* One top row: while the connection is good the panel's logo row is left out (its words
     stay for a screen reader) and its dot moves beside the title. */
  .otp-advice .otc:has(.otc-dot[data-tone="live"], .otc-wait[data-whole="true"]) .otc-head { ${UNSEEN} }
  .otp-draft:has(#otp-heading) .otp-head h1 { font-size: min(var(--ot-text-lg), 8vw); }
  .otp-advice .otc-clock { min-height: 0; padding-block: 8px; }
  .otp-advice .otc-shape[data-is="clock"] { height: 62px; }
  /* Room for a sale in two lines, so that nothing under it moves from sale to sale. */
  .otp-advice .otc-clock:has(.otc-clock-money) { min-height: 74px; }
  /* My team is one line; the positions show when it is opened. */
  .otp-advice button.otc-foot { min-height: 44px; padding-block: 8px; }
  .otp-advice .otc-foot-main > :not(.otc-foot-line) { display: none; }
}
/* Draft over: the page's header carries the logo, so the panel's own row goes (#1593). */
.otp-draft:has(.otp-done) .otp-advice .otc-head:not(:has(button)) { ${UNSEEN} }
/* The panel already says it, right beside: whose turn it is, the money, the last sale and who
   is up for bids. The words stay for a screen reader (and for focus, after a pick), and show
   again when the panel has lost its connection. */
.otp-draft:not([data-alone]):has(.otc-clock:not([data-behind="true"])) #otp-turn { ${UNSEEN} }
.otp-draft:has(.otc-clock:not([data-behind="true"]) .otc-clock-money) :is(.otp-money, .otp-auction > .otp-note) { ${UNSEEN} }
.otp-draft:has(.otc-clock:not([data-behind="true"]) .otc-clock-money) .otp-auction:not(:has(.otp-block)) { padding: 0; }
.otp-draft:has(.otc-clock:not([data-behind="true"])):has(.otc-block) .otp-up { ${UNSEEN} }
/* The panel's own short-window rule (it scrolls as one) is for the extension; here the panel sits in a box of limited height and keeps scrolling inside it. */
@media (max-height: 479px) { .otp-advice > .otc { overflow-y: hidden; } .otp-advice > .otc .otc-main, .otp-advice > .otc .otc-body, .otp-advice > .otc .otc-sheet { flex: 1 1 auto; overflow-y: auto; } }
@media (prefers-reduced-motion: reduce) { .otp-advised button { transition: none; } }
${PRACTICE_SIDEWAYS_CSS}`;
