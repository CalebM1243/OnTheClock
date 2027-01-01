/**
 * What the panel looks like inside a draft room, on top of the shared sheet
 * (`ui/styles.ts`, which the website's live page and Practice use too). Here it is a
 * strip beside somebody else's page on a laptop: short, and on ESPN sometimes narrow. So
 * the headings use the site's condensed font (more words to a line), what repeats gets
 * out of the way, and the best pick, why, and the next choices stand on the first screen.
 */
import { NEXT_PICKS_CSS } from "../ui/NextPicks";

/** Out of sight, still read aloud. */
const UNSEEN =
  "position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap;";

/** On the person's turn where there is little room, what a phone does (ui/styles.ts): two
 * lines of reasons, the rest behind "Why", and the table's headings on one line. */
const SHORT_TURN = `
  .otc-card-lead[data-turn="true"] { --otc-name: 28px; --otc-key: 28px; }
  .otc-card-lead[data-turn="true"] .otc-reasons-row[data-open="false"] > ul { gap: 0; min-height: 2.7em; max-height: 2.7em; overflow: hidden; flex-wrap: wrap; }
  .otc-card-lead[data-turn="true"] .otc-reasons-row[data-open="false"] > ul > li { width: 100%; }
  /* "Why" stands on the first reason's line (20 px of its 44). */
  .otc-card-lead[data-turn="true"] .otc-reasons-row[data-open="false"] { align-items: flex-start; }
  .otc-card-lead[data-turn="true"] .otc-reasons-row[data-open="false"] > .otc-reasons-why { margin-block: -12px; }
  .otc-table[data-turn="true"] .otc-role-rest { ${UNSEEN} }
  .otc-card-lead[data-turn="true"][data-was="true"] .otc-reasons-row[data-open="false"] > ul { min-height: 1.35em; max-height: 1.35em; }
  .otc-card-lead[data-turn="true"] .otc-was { margin-top: -8px; line-height: 20px; }
  .otc-card-lead[data-turn="true"] .otc-reasons-row[data-open="false"] ~ .otc-why { display: none; }
  .otc-table[data-turn="true"] .otc-head-short { display: inline; }
  .otc-table[data-turn="true"] .otc-head-full { ${UNSEEN} }
  .otc-table[data-cols^="options"][data-turn="true"] .otc-row-head { white-space: nowrap; }
`;

export const ROOM_CSS = `${NEXT_PICKS_CSS}
.otc {
  --ot-font-head: "Barlow Condensed", "Arial Narrow", system-ui, sans-serif;
  --otc-name: 32px; --otc-key: 32px; --otc-face: 56px;
  /* The sizes the shared pieces ask the website for. */
  --ot-text-xs: 12px; --ot-text-sm: 13px; --ot-text-md: 15px;
  container: room / inline-size;
}
.otc-brand { font-size: 24px; line-height: 1; }
.otc-clock-sub { text-wrap: pretty; }
/* Not in a window zoomed so far that the shared sheet pins the clock as one small line. */
@media (min-height: 480px) {
  .otc-head { padding: 8px 12px 8px 16px; }
  /* As tall whoever is up, also when a long team name takes a second line: nothing moves. */
  .otc-clock { min-height: 72px; padding: 6px 16px; }
  .otc-clock[data-mode="complete"] { min-height: 0; }
  .otc-clock-head { font-size: 24px; line-height: 1; }
  .otc-clock[data-mode="mine"] .otc-clock-head { font-size: 32px; }
  .otc-clock-time { padding: 0; }
}
.otc-tabs { margin-top: 0; }
.otc-body { padding: 8px 12px 24px; }
.otc-fade { gap: 12px; }
.otc-lead { gap: 4px; }
.otc-money { font-size: 24px; }

/* A toss-up's three players in one row, and whom they lead to: the second likeliest waits
   behind "Why", as on a phone. */
.otc-level-tile { flex-basis: 88px; padding: 6px; }
.otd-next-says { line-height: 1.35; }
.otc-reasons-row[data-open="false"] ~ .otd-next .otd-next-one + .otd-next-one { display: none; }

/* A word with nothing to press (ESPN's ranking still being read): a quiet line, not a card. */
.otc-notice[data-kind="info"]:not(:has(button, a)) { margin: 8px 16px 0; padding: 0; background: none; color: var(--muted); }

/* The roster strip gets the whole width of the bar: nine or ten slots stand in one row. */
button.otc-foot { position: relative; }
.otc-foot-line { padding-right: 28px; }
.otc-foot-arrow { position: absolute; top: 9px; right: 14px; }
.otc-strip:not(:has(i:empty)) { gap: 3px; grid-template-columns: repeat(auto-fit, minmax(26px, 1fr)); }

.otc-plan-flag { white-space: nowrap; }

/* The row of places says what is still needed; the words go where it shows (it is put away
   on the clock in a short window, below). */
@media (min-height: 761px) { .otc-foot:has(.otc-strip i:not(:empty)) .otc-foot-text[data-need] { ${UNSEEN} } }
@media (max-height: 760px) { .otc-clock:not([data-mode="mine"]) ~ .otc-foot:has(.otc-strip i:not(:empty)) .otc-foot-text[data-need] { ${UNSEEN} } }

@media (max-height: 800px) {${SHORT_TURN}}
/* Shorter still: a toss-up with its "who next" keeps one line of reasons. */
@media (max-height: 699px) {
  .otc-card-lead[data-turn="true"]:has(.otd-next) .otc-reasons-row[data-open="false"] > ul { min-height: 1.35em; max-height: 1.35em; }
}

/* Beside ESPN's room on a small laptop. */
@container room (max-width: 379px) {${SHORT_TURN}
  .otc-full { ${UNSEEN} }
  .otc-tight { display: inline; }
  .otc-player-sub { display: block; white-space: nowrap; text-overflow: ellipsis; }
  .otc-status[data-label="Reconnecting"] .otc-status-word { ${UNSEEN} }
  /* "Checking the rest of the draft…" stays on the button's line, and says "so far" too. */
  .otc-card-lead .otc-card-top { flex-wrap: nowrap; }
  .otc-card-lead .otc-label { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .otc-card-lead .otc-card-end { flex-shrink: 0; }
  .otc-sofar { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  .otc-find-btn { min-width: 36px; padding: 0 8px; }
  .otc-lead .op-l { --d: 48px; }
  /* A toss-up's three still stand in one row. */
  .otc-level-tile { flex-basis: 68px; padding: 6px 5px; column-gap: 4px; }
  .otc-level-tile .op-pic { --d: 20px; }
  .otc-level-name { font-size: 13px; }
  .otc-card-lead[data-turn="true"]:has(.otd-next) .otc-reasons-row[data-open="false"] > ul { font-size: 13px; }
  .otd-next th:first-child { width: 27%; } .otd-next thead th + th { width: 36.5%; }
  .otc-wait[data-open="false"] .otc-wait-row { padding: 4px 2px; gap: 3px; }
  .otc-strip:not(:has(i:empty)) { grid-template-columns: repeat(auto-fit, minmax(24px, 1fr)); }
  .otc-lead-who { gap: 12px; }
  .otc-tab { font-size: 13px; }
  .otc-player { gap: 8px; }
  .otc-player .op-pic { --d: 28px; }
  .otc-row, .otc-row-head { gap: 0 8px; }
  .otc-table[data-cols="options"] .otc-row, .otc-table[data-cols="options"] .otc-row-head { grid-template-columns: minmax(0, 1fr) 40px 56px; }
  .otc-table[data-cols="options-plain"] .otc-row, .otc-table[data-cols="options-plain"] .otc-row-head { grid-template-columns: minmax(0, 1fr) 40px; }
  .otc-table[data-cols="odds"] .otc-row, .otc-table[data-cols="odds"] .otc-row-head { grid-template-columns: minmax(0, 1fr) 32px 48px 48px; }
  .otc-budget { grid-template-columns: 1fr 1fr; }
  .otc-lineup td.num { white-space: normal; }
  /* "17.9" over "a week", so his name has the width. */
  .otc-lineup td.num b { max-width: 4em; }
  .otc-plan-who > .otc-dynasty-line, [role="cell"] > .otc-dynasty-line, .otc-plan-who > .otc-why, [role="cell"] > .otc-why, .otc-plan-who > .otc-news, [role="cell"] > .otc-news { margin-left: 36px; }
}
@container room (max-width: 310px) {
  .otd-next-says { gap: 2px; font-size: 12px; } .otd-next-says .otc-reasons-why { padding-left: 4px; } .otc-level-tile { padding-block: 4px; }
  .otc-wait[data-open="false"] .otc-wait-row { font-size: 12px; gap: 2px; padding: 4px 0; } .otc-wait-show { padding-left: 4px; }
  .otc-head { flex-wrap: nowrap; gap: 8px; padding-left: 12px; padding-right: 8px; } .otc-head-right { flex-shrink: 0; gap: 4px; }
  .otc-brand { min-width: 0; font-size: 22px; }
  .otc-clock { margin: 0 8px; padding: 6px 12px; gap: 8px; }
  .otc-lead .op-l { --d: 40px; } .otc-lead-who { gap: 8px; }
  .otc-find-pos { gap: 2px; } .otc-find-btn { min-width: 32px; }
  .otc-tabs { margin: 0 8px; }
  /* Once the draft is over: a fourth tab, and the report as wide as the panel. */
  .otc-tabs:has(> :nth-child(4)) { gap: 0; } .otc-tabs:has(> :nth-child(4)) .otc-tab { flex-basis: auto; padding: 0; font-size: 12.5px; }
  .otc-report-mine { padding: 12px; }
  .otc-body { padding: 8px 8px 24px; }
  .otc-card { padding-left: 12px; padding-right: 12px; }
  button.otc-foot { padding-left: 12px; padding-right: 12px; }
  .otc-seg-btn { padding: 0 2px; }
  .otc-strip:not(:has(i:empty)) { gap: 2px; }
}

@media (min-height: 480px) {
  @container room (max-width: 379px) { .otc-clock[data-mode="mine"] .otc-clock-head { font-size: 24px; } }
  @container room (max-width: 310px) { .otc-clock[data-mode="mine"] .otc-clock-time { font-size: 32px; } }
}

/* "Updating for the latest pick…" floats above the footer, clear of the pick and Find. */
.otc-updating { order: 1; top: auto; bottom: 16px; margin: -44px 0 0; }

/* The grey shapes shown while the draft connects, at the sizes above, so that nothing jumps
   when the draft comes. */
.otc-wait[data-whole="true"] { margin-top: -8px; }
.otc-shape[data-is="clock"] { height: 72px; }
.otc-shape-tabs { margin-top: -12px; }
.otc-shape[data-is="disc"] { width: 56px; height: 56px; }

/* On the clock in a short window the next choices matter more than the roster's picture,
   whose words stay. It is the last thing in the panel: nothing above it moves. */
@media (max-height: 760px) {
  .otc-clock[data-mode="mine"] ~ .otc-foot .otc-strip { display: none; }
  .otc-clock[data-mode="mine"] ~ button.otc-foot { min-height: 44px; }
  .otc-clock[data-mode="mine"] ~ .otc-foot .otc-foot-arrow { top: 14px; }
}
`;
