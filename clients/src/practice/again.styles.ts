/** The end of a practice draft, the past ones, the draft board and the board's toolbar. */
import { DRAFT_BOARD_CSS } from "../ui/draft-board.styles";
import { NARROW, WIDE } from "./sideways.styles";

export const AGAIN_CSS = `
${DRAFT_BOARD_CSS}.otp-grade { flex: none; min-width: 44px; height: 40px; padding: 0 6px; box-sizing: border-box; display: inline-flex; align-items: center; justify-content: center; border-radius: var(--ot-radius-md); background: color-mix(in srgb, var(--c) 18%, var(--ot-surface)); color: var(--c); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; line-height: 1; --c: var(--ot-pos-def); }
.otp-grade[data-tone="a"] { --c: var(--ot-pos-rb); }
.otp-grade[data-tone="b"] { --c: var(--ot-pos-wr); }
.otp-grade[data-tone="d"] { --c: var(--ot-pos-qb); }
.otp-grade-big, .otp-grade-wait { flex: none; box-sizing: border-box; min-width: 88px; height: 88px; border-radius: var(--ot-radius-lg); font-size: var(--ot-text-big); }
.otp-grade-wait { background: var(--ot-inset); }
/* The room its words will take: the page under them stays where it is when the grade comes. */
.otp-grade-wait + div { min-height: calc(100 * var(--ot-u, 1px)); }

.otp-finish { grid-column: 1 / -1; display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: var(--ot-space-4) var(--ot-space-6); padding: var(--ot-space-4); border-radius: var(--ot-radius-lg); background: linear-gradient(100deg, var(--ot-accent-bg), var(--ot-surface) 75%); box-shadow: var(--ot-lead-shadow); }
.otp-finish-top { flex: 1 1 260px; display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2) var(--ot-space-4); min-width: 0; }
.otp-finish-top > div { flex: 1 1 0; min-width: 0; }
.otp-finish-top > :is(.otp-grade, .otp-grade-wait) { align-self: flex-start; }
.otp-finish h2, .otp-past h2 { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.otp-finish p { margin: 4px 0 0; color: var(--ot-text-2); line-height: 1.4; }
.otp-finish .otp-finish-top h2 { font-family: inherit; font-size: var(--ot-text-sm); font-weight: 600; color: var(--ot-text-2); }
.otp-finish-place { display: block; font-family: var(--ot-font-head); font-size: min(var(--ot-text-big), 14vw); font-weight: 700; line-height: 1; margin: 2px 0; }
.otp-finish-words { color: var(--ot-text-2); line-height: 1.4; }
/* As many whole players as the width holds: the rest wrap out of sight. */
.otp-finish-team { flex: 1 1 100%; min-width: 0; list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(calc(20px + 60 * var(--ot-u, 1px)), 1fr)); grid-template-rows: auto; grid-auto-rows: 0; column-gap: 4px; overflow: hidden; }
.otp-finish-team li { min-width: 0; overflow: hidden; display: flex; flex-direction: column; align-items: center; font-size: var(--ot-text-xs); line-height: 1.35; color: var(--ot-text-2); font-variant-numeric: tabular-nums; white-space: nowrap; }
.otp-finish-team .op-lead { margin: 0 0 6px; }
.otp-finish-team b { max-width: 100%; overflow: hidden; text-overflow: ellipsis; font-size: var(--ot-text-sm); font-weight: 600; color: var(--ot-text); }
@media (prefers-reduced-motion: no-preference) {
  .otp-finish-top[data-came="true"] .otp-grade-big { animation: otp-settle .32s cubic-bezier(.2, .9, .3, 1.2) both; }
  .otp-finish-top[data-came="true"] :is(.otp-finish-place, .otp-finish-words) { animation: otp-come .24s ease-out .1s both; }
}
@keyframes otp-settle { from { opacity: 0; transform: scale(.8); } }
@keyframes otp-come { from { opacity: 0; } }
.otp-chart { list-style: none; margin: 0; padding: 0; display: flex; align-items: flex-end; gap: 8px; min-width: 0; }
.otp-chart li { display: flex; flex-direction: column; align-items: center; gap: 4px; min-width: 34px; font-size: var(--ot-text-xs); color: var(--ot-muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.otp-chart-bar { width: 22px; height: calc(12px + var(--share) * 40px); border-radius: 2px 2px 0 0; background: var(--ot-line-strong); }
.otp-chart li[data-now] { color: var(--ot-text); font-weight: 700; }
.otp-chart li[data-now] .otp-chart-bar { background: var(--ot-accent-mark); }
.otp-spent { flex: 1 1 100%; min-width: 0; }
.otp-spent h3 { margin: 0; font-size: var(--ot-text-md); font-weight: 700; }
.otp-spent-bar { display: flex; gap: 2px; height: 10px; margin: 8px 0; border-radius: var(--ot-radius-sm); overflow: hidden; }
.otp-spent-bar i { flex: 0 1 0; min-width: 3px; background: var(--pos, var(--ot-line-strong)); }
.otp-spent-bar i[data-left] { background: var(--ot-inset); box-shadow: inset 0 0 0 1px var(--ot-line-strong); }
.otp-spent ul { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 4px 16px; color: var(--ot-text-2); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otp-spent li[data-pos]::before { content: ""; display: inline-block; width: 8px; height: 8px; margin-right: 6px; border-radius: 2px; background: var(--pos); }
.otp-spent b { color: var(--ot-text); }
.otp-spent ul.otp-against { display: grid; gap: 4px; margin-top: var(--ot-space-2); }
.otp-again { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 12px; }
.otp-pick-spot { display: flex; flex-direction: column; gap: 6px; font-size: var(--ot-text-sm); font-weight: 600; color: var(--ot-text-2); }
.otp-pick-spot select { height: 48px; min-width: 150px; box-sizing: border-box; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-inset); color: var(--ot-text); padding: 0 12px; font: inherit; font-size: max(16px, 1em); }
.otp-again > button { min-height: 48px; padding: 0 28px; border-radius: var(--ot-radius-md); border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
.otp-again > button:disabled { opacity: .55; cursor: default; }
.otp-again > button:focus-visible, .otp-pick-spot select:focus-visible, .otp-past summary:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otp-draft:has(.otp-finish) :is(.otp-board, .otp-advice) { grid-row: 2; }
/* The card has said the draft is over, the grade and the place: the panel goes on from there. */
.otp-draft:has(.otp-finish) :is(.otp-status, .otc-clock) { display: none; }
.otp-draft:has(.otp-finish .otp-grade) .otc-report-mine-top { display: none; }
.otp-draft:has(.otp-finish .otp-grade) .otc-report-mine .otc-odds-grid { padding-top: 0; border-top: 0; }

.otp-finish-top > .otp-since { flex: 1 1 100%; }
.otp-differently { flex: 1 1 100%; min-width: 0; }
.otp-differently summary { display: flex; align-items: center; min-height: 44px; cursor: pointer; font-weight: 700; color: var(--ot-link); }
.otp-differently ol { list-style: none; margin: 8px 0 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 8px; }
.otp-differently li button { display: flex; align-items: center; gap: 12px; width: 100%; height: 100%; min-height: 48px; padding: 6px 12px; box-sizing: border-box; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-surface); color: var(--ot-text); font: inherit; font-size: var(--ot-text-sm); text-align: left; cursor: pointer; }
.otp-differently li button:disabled { opacity: .55; cursor: default; }
.otp-differently .otp-no { flex: none; min-width: 64px; color: var(--ot-muted); }
.otp-differently :is(summary, button):focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }

.otp-past { margin-top: var(--ot-space-6); display: flex; flex-direction: column; gap: 12px; }
.otp-past-list { list-style: none; margin: 0; padding: 0; border-radius: var(--ot-radius-lg); background: var(--ot-surface); overflow: hidden; }
.otp-past-list > li + li { border-top: 1px solid var(--ot-line); }
.otp-past summary { display: flex; align-items: center; gap: 12px; min-height: 60px; padding: 8px var(--ot-space-4); box-sizing: border-box; cursor: pointer; }
.otp-past summary:focus-visible { outline-offset: -2px; }
.otp-past-odds { display: flex; flex-direction: column; align-items: flex-end; line-height: 1.3; font-weight: 700; font-variant-numeric: tabular-nums; }
.otp-past-odds small { font-weight: 400; font-size: var(--ot-text-sm); color: var(--ot-muted); }
.otp-past details > .ot-btn { margin: 0 var(--ot-space-4) 8px; }
.otp-past details > .otp-note { padding: 0 var(--ot-space-4) 8px; }
.otp-past-team { list-style: none; margin: 0; padding: 0 var(--ot-space-4) 12px; display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); }
.otp-past-team li { display: flex; align-items: center; gap: 8px; min-height: 40px; font-size: var(--ot-text-sm); }
.otp-past-name { min-width: 0; overflow-wrap: anywhere; }
.otp-differently li .op-lead, .otp-kept li .op-lead { margin-right: var(--ot-space-2); }
.otp-kept li > b { display: flex; align-items: center; }
.otp-habits { border-radius: var(--ot-radius-lg); background: var(--ot-surface); }
.otp-past .otp-habits > summary { font-weight: 700; }
.otp-habits-body { display: flex; flex-direction: column; gap: 8px; padding: 0 var(--ot-space-4) var(--ot-space-4); }
.otp-habits > .otp-note { padding: 0 var(--ot-space-4) var(--ot-space-4); }
.otp-habits-body :is(h3, p, ol, ul, dl, dd) { margin: 0; }
.otp-habits-body h3 { margin-top: var(--ot-space-3); font-size: var(--ot-text-base); }
.otp-habits-kind { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-weight: 600; }
.otp-habits-kind select { min-height: 44px; min-width: 0; max-width: 100%; flex: 1 1 12rem; }
.otp-habits-players, .otp-habits-starts { list-style: none; padding: 0; }
.otp-habits-players li { display: flex; align-items: center; gap: 8px; min-height: 44px; font-size: var(--ot-text-sm); }
.otp-habits-players .otp-past-name { flex: 1; }
.otp-habits small { display: block; color: var(--ot-muted); }
.otp-habits-share { flex: none; font-weight: 700; font-variant-numeric: tabular-nums; }
.otp-habits-all { align-self: flex-start; min-height: 44px; padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-surface); color: var(--ot-text); font: inherit; font-weight: 600; cursor: pointer; }
.otp-habits-spots div { display: flex; gap: var(--ot-space-3); padding-block: 4px; }
.otp-habits-spots dt { flex: none; min-width: 4.5em; font-weight: 700; }
.otp-habits-spots dd { min-width: 0; overflow-wrap: anywhere; }

.otp-head h1 { flex: 1 1 90px; }
.otp-head-buttons { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.otp-head:has(.otp-confirm) .otp-head-buttons { flex: 1 1 100%; justify-content: flex-start; }
.otp-head:has(.otp-confirm) .otp-undo-mine { display: none; }
.otp-undo-mine:disabled { opacity: .55; cursor: default; }
.otp-advice[hidden] { display: none; }
.otp-covered { grid-column: 2; grid-row: 1; display: flex; flex-direction: column; align-items: flex-start; gap: 12px; padding: var(--ot-space-6) var(--ot-space-4); border-radius: var(--ot-radius-lg); background: var(--ot-surface); }
.otp-covered h2 { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.otp-covered p { margin: 0; color: var(--ot-text-2); line-height: 1.4; }
.otp-finish-top > .otp-agreed { flex: 1 1 100%; }
.otp-agreed { font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.otp-agreed summary { cursor: pointer; display: flex; align-items: center; gap: 0; min-height: 44px; padding: 0; line-height: 1.4; }
.otp-agreed summary:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otp-agreed table { width: 100%; max-width: 520px; table-layout: fixed; border-collapse: collapse; line-height: 1.3; }
.otp-agreed :is(th, td) { padding: 6px 8px 6px 0; text-align: left; vertical-align: top; font-weight: 400; color: var(--ot-text); overflow-wrap: break-word; }
.otp-agreed th { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otp-agreed :is(th, td):first-child { width: 48px; color: var(--ot-muted); font-variant-numeric: tabular-nums; }

.otp-tools { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
.otp-tools .ot-seg { flex-wrap: nowrap; }
.otp-tools-more { display: flex; flex-wrap: wrap; gap: 8px; }
.otp-tools .otp-note { flex: 1 1 100%; } .otp-tools .otp-note:empty { position: absolute; }
@media (pointer: coarse) { .otp-tools .ot-seg button { min-height: 44px; } }

/* The person's column is one faint band behind its boxes; only the box on the clock has an outline. */

@media ${WIDE} {
  /* The way on is a button under the fold, no wider than its words. */
  .otp-finish > .otp-next { flex: 0 1 auto; box-sizing: border-box; min-height: 48px; }
  .otp-board > .otp-grid-box { flex: 1 1 auto; min-height: 200px; max-height: none; }
  .otp-draft:has(.otp-finish) .otp-board { height: auto; max-height: calc(100dvh - 24px); }
  .otp-draft:has(.otp-finish) .otp-grid-box { flex: 0 0 auto; }
  /* The title and "New draft" stay first, above the end card (as on a phone). */
  .otp-draft:has(.otp-finish) { position: relative; padding-top: 72px; }
  .otp-draft.otp-draft:has(.otp-finish) .otp-board { position: static; }
  .otp-draft:has(.otp-finish) .otp-head { position: absolute; top: 14px; left: 16px; right: 16px; }
}
@media (max-width: 350px) {
  .otp-head:has(.otp-undo-mine) h1 { font-size: var(--ot-text-lg); }
}
@media ${NARROW} {
  .otp-covered { grid-column: 1; grid-row: auto; margin: 0 12px; padding: var(--ot-space-4); }
  .otp-finish { margin: 0 12px 12px; }
  .otp-grade-big, .otp-grade-wait { min-width: 76px; height: 76px; }
  .otp-grade-wait + div { min-height: calc(124 * var(--ot-u, 1px)); }
  .otp-draft:has(.otp-finish) :is(.otp-board, .otp-advice) { grid-row: auto; }
  .otp-again, .otp-chart { flex: 1 1 100%; }
  /* The button stays beside the spot when the spot's words get longer (its grade is in). */
  .otp-again .otp-pick-spot { flex: 1 1 200px; } .otp-again > button { flex: 1 0 auto; padding: 0 16px; }
  /* The faces go straight under the grade. */
  .otp-finish-top { order: -3; } .otp-finish > .otp-chart { order: -2; } .otp-finish-team { order: -1; }
  .otp-chart li { flex: 1 1 0; max-width: 60px; }
}
@media (forced-colors: active) { .otp-chart-bar { background: CanvasText; } }
/* A wide screen: the finished board has the whole width, the report under it (#2806). */
@media (min-width: 1100px) {
  .otp-draft.otp-draft:has(.otp-done, .otp-finish) { grid-template-columns: minmax(0, 1fr); max-width: 1440px; }
  .otp-draft.otp-draft:has(.otp-done, .otp-finish) .otp-board { grid-column: 1; grid-row: 1; height: auto; max-height: none; }
  .otp-draft.otp-draft:has(.otp-done, .otp-finish) .otp-advice { grid-column: 1; grid-row: 2; position: static; height: auto; width: 100%; max-width: 760px; justify-self: center; }
  .otp-draft.otp-draft:has(.otp-finish) .otp-board { grid-row: 2; }
  .otp-draft.otp-draft:has(.otp-finish) .otp-advice { grid-row: 3; }
  .otp-draft.otp-draft:has(.otp-done, .otp-finish) .otp-board-grid { --cell: calc(104 * var(--ot-u, 1px)); }
}
`;
