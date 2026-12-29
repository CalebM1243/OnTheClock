/** The Lineup tab's own styles (after the league page's shared ones). */
import { MEETS_CSS } from "./meets.styles";
import { FIX_CSS } from "./fix-row.styles";

export const LINEUP_CSS = `${MEETS_CSS}${FIX_CSS}
.otl-anyway { margin: var(--ot-space-2) 0 0; font-size: var(--ot-text-lg); }
.otl-lineup, .otl-wv, .otl-lineup-left, .otl-lineup-right, .otl-lineup-low { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
.otl-wv-left, .otl-wv-right { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
.otl-wv-head { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-lineup-low:empty { display: none; }
/* With nothing in it to see, it takes no gap either. */
.otl-wv-head:not(:has(> :not(.otl-sr))) { display: contents; }
.otl-best-foot { display: contents; }
.otl-seat-out { display: none; }
@media (min-width: 900px) {
  .otl-wv { display: grid; column-gap: var(--ot-space-4); grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); align-items: start; }
  .otl-wv > * { grid-column: 1 / -1; }
  .otl-wv > .otl-wv-left { grid-column: 1; }
  .otl-wv > .otl-wv-right { grid-column: 2; }
  .otl-wv > .otl-whatsnew { grid-row: 4; }
  .otl-wv:not(:has(> .otl-wv-head > :not(.otl-sr))) { margin-top: calc(-1 * var(--ot-space-3)); }
  .otl-wv > .otl-wv-head { grid-row: 1; }
  .otl-wv > .otl-wv-left { grid-row: 2; }
  /* The moves close up, beside the defense, who is trending and the roster. */
  .otl-wv { grid-template-rows: auto auto 1fr; }
  .otl-wv > .otl-wv-right { grid-row: 2 / span 2; }
  /* The matchup and who could go out across the top; then your lineup, large, always on the
     left, and on the right what to do, the other choices and the weeks ahead. No row gap: an
     empty row (no notice, no one going out) would still take its own. */
  .otl-lineup[data-wide="true"] { display: grid; column-gap: var(--ot-space-4); row-gap: 0; align-items: start; grid-template-columns: minmax(0, 8fr) minmax(0, 5fr); grid-template-rows: auto auto auto auto auto auto auto auto 1fr; }
  .ots-frame .otl-lineup[data-wide="true"] > * { grid-column: 1 / -1; margin-bottom: var(--ot-space-3); }
  .ots-frame .otl-lineup[data-wide="true"] > .otl-match { grid-row: 2; }
  .ots-frame .otl-lineup[data-wide="true"] > .otl-lineup-risk { grid-row: 3; }
  .ots-frame .otl-lineup[data-wide="true"] > .otl-lineup-right { grid-column: 1; grid-row: 4 / span 6; }
  .ots-frame .otl-lineup[data-wide="true"] > .otl-lineup-left { grid-column: 2; grid-row: 4; }
  .ots-frame .otl-lineup[data-wide="true"] > .otl-lineup-low { grid-column: 2; grid-row: 5; }
  .ots-frame .otl-lineup[data-wide="true"] > .otl-lineup-ahead { grid-column: 2; grid-row: 6; }
  .ots-frame .otl-lineup[data-wide="true"] > .otl-notes { grid-column: 2; grid-row: 7; }
  .ots-frame .otl-lineup[data-wide="true"] > .otl-lineup-about { grid-column: 2; grid-row: 8; }
  .ots-frame .otl-lineup[data-wide="true"] > .otl-whatsnew { grid-row: 10; }
  .ots-frame .otl-lineup[data-wide="true"][data-busy] > .otl-lineup-right { grid-row: 4; }
  .ots-frame .otl-lineup[data-wide="true"][data-busy] > .otl-lineup-left { grid-row: 4 / span 2; }
  .ots-frame .otl-lineup[data-wide="true"][data-busy] > .otl-lineup-low { grid-column: 1; grid-row: 5 / span 5; }
  /* Under the lineup they have its width: two stand side by side. */
  .otl-lineup[data-wide="true"][data-busy] > .otl-lineup-low { flex-direction: row; flex-wrap: wrap; align-items: flex-start; }
  .otl-lineup[data-wide="true"][data-busy] > .otl-lineup-low > * { flex: 1 1 18em; min-width: 0; }
  .otl-best-foot { display: flex; flex-wrap: wrap; align-items: flex-start; gap: var(--ot-space-3); margin-top: var(--ot-space-3); }
  .ots-frame .otl-best-foot > * { margin-top: 0; margin-bottom: 0; }
  .ots-frame .otl-best-foot > details.otl-any { flex: 1 1 14em; margin: 0; border-top: 0; }
  .ots-frame .otl-best-foot > details.otl-any[open] { flex-basis: 100%; }
  .otl-seat-out { display: inline-flex; align-items: center; min-height: 24px; margin-left: var(--ot-space-2); padding: 0 var(--ot-space-2); border: 1px solid var(--ot-bad); border-radius: var(--ot-radius-pill); background: none; color: var(--ot-bad); font: inherit; font-size: var(--ot-text-sm); font-weight: 700; cursor: pointer; position: relative; z-index: 2; }
  .otl-seats .otl-slot.ot-hue { color: var(--pos, var(--ot-muted)); }
  .ots-frame .otl-seats .otl-seat-pts { font-size: var(--ot-text-xl); }
}
.otl-lineup p.ots-card { margin: 0; }
.otl-notes:empty { display: none; }
.otl-lineup-about { grid-column: 1 / -1; }
.otl-lone { container-type: inline-size; }
.ots-card > p + .otl-swaps, .ots-card > p + .otl-lone { margin-top: var(--ot-space-3); }
.otl-swaps { container-type: inline-size; list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otl-swap { padding: var(--ot-space-3) 0; min-width: 0; }
.otl-swap:first-child { padding-top: 0; }
.otl-swaps:last-child > .otl-swap:last-child, .otl-lone > .otl-swap { padding-bottom: 0; }
.otl-swap + .otl-swap { border-top: 1px solid var(--ot-line); }
.otl-compare { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-compare-fold table { display: table; width: 100%; min-width: 0; table-layout: fixed; border-collapse: collapse; font-size: var(--ot-text-sm); }
.otl-compare-fold th, .otl-compare-fold td { text-align: left; vertical-align: top; padding: var(--ot-space-2) var(--ot-space-2) var(--ot-space-2) 0; white-space: normal; overflow-wrap: break-word; text-transform: none; letter-spacing: 0; font-variant-numeric: tabular-nums; }
.otl-compare-fold tbody tr { border-top: 1px solid var(--ot-line); }
.otl-compare-fold tbody th { font-weight: 400; color: var(--ot-muted); }
.otl-compare-fold col.otl-compare-label { width: 30%; }
.otl-compare-fold thead th { color: var(--ot-text); font-weight: 600; }
.otl-compare-fold small { display: block; font-size: var(--ot-text-xs); color: var(--ot-muted); }
.otl-compare-fold p { margin: var(--ot-space-2) 0 0; }
.otl-compare-fold td { color: var(--ot-text); }
@media (max-width: 359px) { .otl-compare-fold table, .otl-compare-fold small { font-size: var(--ot-text-xs); } .otl-compare-fold col.otl-compare-label { width: 33%; } }
.otl-hole > .ot-btn { margin: var(--ot-space-2) 0 0 50px; }
section.otl-danger { border: 2px solid var(--ot-bad); }
.ots-card .otl-warning { margin: 0 0 var(--ot-space-3); color: var(--ot-bad); font-weight: 700; }
.otl-mine td { font-weight: 700; }
.ots-card .otl-risks { list-style: none; margin: 0; padding: 0; }
.otl-risk { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 48px; padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); }
.otl-risk:first-child { border-top: 0; }
.otl-risk-who { display: flex; flex: 1; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otl-risk-who small, .otl-risk-chance small { color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 400; }
.otl-risk.otl-mine { font-weight: 700; }
.otl-risk-pts, .otl-risk-chance { font-variant-numeric: tabular-nums; text-align: right; white-space: nowrap; }
.otl-risk-pts { min-width: 3.2em; }
.otl-risk-chance { min-width: 5.5em; }
.ots-card .otl-line { margin: 0 0 var(--ot-space-1); overflow-wrap: anywhere; }
.ots-card .otl-effect { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.ots-card .otl-face-line { display: flex; align-items: center; }
.otl-face-line .op-lead { flex: none; }
.otl-lineup h2, .otl-wv h2 { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.otl-by-when .ots-icon { vertical-align: -2px; }
.otl-by-when { color: var(--ot-text-2); }
.otl-seat-team { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 600; }
.otl-seat { display: flex; align-items: center; }
.otl-seat .otl-slot { flex: none; width: 44px; }
/* A player's name is not a label: the body size, over his small club line. */
.otl-seat strong { font-size: var(--ot-text-base); font-weight: 650; line-height: 1.25; }
.ots-frame .otl-seats td { height: 47px; padding-top: 5px; padding-bottom: 6px; }
.ots-frame .otl-seats tr:last-child td { border-bottom: 0; }
.ots-frame .otl-seats .otl-seat-pts { padding-right: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.ots-frame .otl-seats th:last-child { padding-right: 0; }
.otl-seats .otl-slot .op-pos { display: block; margin-top: 2px; }
/* What he has done in his game: under his name, in the text's own color, so it reads before his game's score. */
.otl-seat-did { display: block; color: var(--ot-text-2); font-size: var(--ot-text-sm); font-weight: 500; line-height: 1.3; font-variant-numeric: tabular-nums; }
/* Each part stays whole on a line; one too long for the row wraps inside itself, never widening the card. */
.otl-seat-did > span { display: inline-block; white-space: pre-wrap; }
.otl-seat-under { display: block; color: var(--ot-muted); font-family: var(--ot-font); font-size: var(--ot-text-xs); font-weight: 500; line-height: 1.3; white-space: nowrap; }
.otl-best { container-type: inline-size; }
.otl-seats .otl-seat .otl-slot { width: max(44px, 3.3em); min-width: 0; }
.otl-seat-when { margin-left: -4px; white-space: nowrap; }
.otl-seat-when::before { content: "· "; }
/* On a line of its own, after an injury tag, it has nothing to be parted from. */
.op-turn + span > .otl-seat-when { margin-left: 0; }
.op-turn + span > .otl-seat-when::before { content: none; }
.otl-seat-when[data-live="true"] { color: var(--ot-good); }
.otl-seat-score { white-space: nowrap; font-variant-numeric: tabular-nums; }
/* After the score it is running text, with a space before it already. */
.otl-seat-score + .otl-seat-when { margin-left: 0; }
@container (max-width: 20em) {
  .otl-seat-when { margin-left: 0; white-space: normal; }
  .otl-seat-when::before { content: none; }
}
/* Large text. */
@container (max-width: 17em) { .otl-seats :is(.otl-seat-under, .otl-seat-when) { white-space: normal; } }
/* Very large text: the name goes under the slot and picture, so a long injury tag has the whole cell. */
@container (max-width: 14em) { .otl-seats .otl-seat { flex-wrap: wrap; } .otl-seats .otl-seat .otl-seat-who { flex: 1 1 100%; } }
.otl-benched { color: var(--ot-text); font-weight: 600; }
/* Under the lineup: the bench and injured reserve, a little quieter than the starters. */
.ots-frame .otl-seats .otl-group th { padding: var(--ot-space-4) 0 var(--ot-space-2); text-align: start; color: var(--ot-text); font-family: var(--ot-font-head); font-size: var(--ot-text-base); font-weight: 700; text-transform: none; border-bottom: 1px solid var(--ot-line); }
.otl-spare strong { font-weight: 500; color: var(--ot-text-2); }
.ots-frame .otl-seats .otl-spare .otl-seat-pts { font-weight: 500; color: var(--ot-text-2); }
/* From the low to the high likely score, on one scale for the lineup; the mark is the points.
   In a narrow card it is a line under his name, in the room the row has anyway. */
.otl-range-bar { position: relative; display: block; height: 10px; border-radius: var(--ot-radius-pill); }
.otl-range-bar::before { content: ""; position: absolute; top: 0; bottom: 0; left: var(--a); width: calc(var(--b) - var(--a)); border-radius: var(--ot-radius-pill); background: var(--ot-other); }
.otl-range-bar::after { content: ""; position: absolute; top: -4px; bottom: -4px; left: calc(var(--p) - 2px); width: 4px; border-radius: var(--ot-radius-pill); background: var(--ot-text); box-shadow: 0 0 0 2px var(--ot-surface); }
/* A game that is on or over: from 0 to his points so far, and a thin tick at his projection. */
.otl-sofar::before { left: 0; width: var(--b); }
.otl-sofar::after { left: calc(var(--p) - 1px); width: 2px; background: var(--ot-text-2); }
.otl-sofar[data-tick="false"]::after { content: none; }
.otl-range-line { height: 4px; margin-top: 5px; background: var(--ot-raised); }
.otl-range-line::after { top: -3px; bottom: -3px; left: calc(var(--p) - 1.5px); width: 3px; }
.otl-range-scale { position: relative; display: block; height: 1.3em; }
.otl-range-scale i { position: absolute; bottom: 0; transform: translateX(-50%); font-style: normal; font-variant-numeric: tabular-nums; }
.otl-range-scale i::before { content: attr(data-n); }
@container (max-width: 33.99em) {
  .otl-seats th:nth-child(2):not(:last-child), .otl-range { display: none; }
  .otl-seats .otl-seat-who { flex: 1; }
}
/* Room for the scale: the bars take all of it, so the points don't stand a page away. */
@container (min-width: 34em) {
  .otl-seat-who .otl-range-line { display: none; }
  .otl-seats td:first-child { white-space: nowrap; }
  .otl-seats td:first-child .otl-seat-who { white-space: normal; width: max-content; max-width: 17em; }
  .ots-frame .otl-seats .otl-range, .ots-frame .otl-seats th:nth-child(2):not(:last-child) { width: 100%; padding-inline: var(--ot-space-4); }
  .ots-frame .otl-seats .otl-range { background: linear-gradient(to right, var(--ot-line) 1px, transparent 1px) 0 0 / var(--ten) 100% content-box border-box; }
  .otl-seats th .otl-range-name { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
}
@media (min-width: 1360px) { .otl-seat strong { overflow-wrap: anywhere; } }
@media (forced-colors: active) { .otl-range-bar { border: 1px solid CanvasText; } .otl-range-bar::before, .otl-range-bar::after { forced-color-adjust: none; } }
.ots-card.otl-fine { display: flex; align-items: center; gap: var(--ot-space-3); font-weight: 600; }
.otl-fine-mark { display: inline-flex; align-items: center; justify-content: center; flex: none; width: 40px; height: 40px; border-radius: 50%; background: var(--ot-good-bg); color: var(--ot-good); }
.otl-checked { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-checked li { display: flex; gap: var(--ot-space-3); color: var(--ot-text-2); font-size: var(--ot-text-base); line-height: 1.45; }
.otl-checked span { flex: none; color: var(--ot-good); line-height: 0; }
.otl-rows { list-style: none; margin: 0; padding: 0; }
.otl-rows li { display: flex; align-items: center; box-sizing: border-box; min-height: 60px; padding: var(--ot-space-2) 0; min-width: 0; border-bottom: 1px solid var(--ot-line); }
.otl-rows .op-lead { flex: none; }
.otl-row-words { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; gap: 2px; padding-right: var(--ot-space-3); overflow-wrap: anywhere; }
.otl-row-words strong { font-weight: 650; line-height: 1.25; }
.otl-rows li:last-child { border-bottom: 0; }
/* The roster is the page's least important list: one line a player on a phone. */
@media (max-width: 899px) {
  .otl-rows li { min-height: 48px; }
  .otl-rows .op-pic { --d: 28px; }
  .otl-row-words { flex-direction: row; flex-wrap: wrap; align-items: baseline; gap: 0 var(--ot-space-2); }
  /* What follows a name stays together: where it does not fit, it all goes under the name. */
  .otl-row-words .op-meta { flex-shrink: 0; max-width: 100%; }
}
/* Two across only where each half holds a name and its number: a side column takes one. */
@media (min-width: 700px) { .otl-rows { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, max(14rem, calc(50% - var(--ot-space-8)))), 1fr)); column-gap: var(--ot-space-8); } }
.otl-seat-who { min-width: 0; }
.otl-notes > * { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-base); color: var(--ot-muted); }
.otl-alertlink { background: none; border: 0; padding: 0 var(--ot-space-1); min-height: 44px; flex: none; color: var(--ot-link); font: inherit; font-size: var(--ot-text-sm); text-decoration: underline; cursor: pointer; }
.otl-slot { display: inline-block; min-width: 3.4em; color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 700; }
.ots-card .otl-steps { margin: var(--ot-space-2) 0; padding-left: 21px; }
.otl-steps li { margin-bottom: var(--ot-space-2); }
.otl-watch { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 44px; margin-bottom: var(--ot-space-3); font-weight: 700; }
.otl-watch input { width: 22px; height: 22px; flex: none; accent-color: var(--ot-accent-mark); }
.ots-card .otl-alert-actions { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); align-items: center; margin: 0; }
.ots-frame details.otl-any { margin: calc(-1 * var(--ot-space-1)) 0 calc(-1 * var(--ot-space-4)); border-top: 1px solid var(--ot-line); }
/* The share button stands between the table and "Compare two of your players". */
.ots-frame .ots-cardshare-open + details.otl-any { margin-top: var(--ot-space-3); }
.ots-frame details.otl-any > summary { display: flex; align-items: center; min-height: 44px; padding: 0; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.ots-frame details.otl-any[open] { padding-bottom: var(--ot-space-3); }
.otl-any-faces .op-lead { margin: 0; }
.otl-any-faces li { position: relative; }
:is(#app, .ots-frame) .otl-any-faces li > .ot-tap { position: absolute; z-index: 1; top: 3px; left: 50%; translate: -50% 0; margin: 0; padding: 0; }
.otl-any-faces li > .ot-tap .ot-tap-over { width: 44px; height: 44px; }
.otl-any h3 { margin: var(--ot-space-4) 0 var(--ot-space-2); font-size: var(--ot-text-sm); color: var(--ot-muted); }
.otl-any-table { scroll-margin: var(--ot-space-4) 0 80px; }
.otl-any-faces { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, calc(92 * var(--ot-u))), 1fr)); gap: var(--ot-space-2); list-style: none; margin: 0; padding: 0; }
.ots-frame .otl-any-faces button:not(.ot-tap) { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-1); width: 100%; min-width: 0; height: 100%; padding: var(--ot-space-2) 2px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: none; box-shadow: none; color: var(--ot-text); font: inherit; font-size: var(--ot-text-sm); line-height: 1.2; white-space: normal; cursor: pointer; }
.ots-frame .otl-any-faces button:not(.ot-tap)[aria-pressed="true"] { border-color: var(--ot-accent-mark); box-shadow: inset 0 0 0 2px var(--ot-accent-mark); background: var(--ot-raised); }
.ots-frame .otl-any-faces button:not(.ot-tap)[aria-pressed="true"] .op-disc { background-color: var(--ot-surface); }
@media (forced-colors: active) { .ots-frame .otl-any-faces button:not(.ot-tap)[aria-pressed="true"] { border: 3px solid Highlight; } }
.otl-any-name { max-width: 100%; overflow-wrap: anywhere; text-align: center; font-weight: 600; }
.otl-any-pts { font-size: var(--ot-text-xs); color: var(--ot-muted); font-variant-numeric: tabular-nums; }
/* Lineup in one column: one card for all there is to do, and closed lines for the rest. */
.otl-lineup:has(> .otl-match[data-small="true"]) .otl-swap .otl-compare-fold { margin: -6px 0 -10px 50px; border: 0; }
.otl-lineup:has(> .otl-match[data-small="true"]) .otl-swap .otl-compare-fold[open] { margin-left: 0; margin-bottom: 0; }
.otl-subs { margin-top: var(--ot-space-3); padding-top: var(--ot-space-3); border-top: 1px solid var(--ot-line); }
.otl-subs h3 { margin: 0 0 var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 650; }
.ots-card .otl-subs p { font-size: var(--ot-text-base); }
.ots-frame .ots-card .otl-subs .otl-window { margin: 0; }
.otl-options > :last-child { margin-bottom: calc(-1 * var(--ot-space-3)); }
.ots-card.otl-options h2 { margin-bottom: 0; }
.otl-option + .otl-option, .otl-options > .otl-any { border-top: 1px solid var(--ot-line); }
.ots-frame .otl-option > summary { display: flex; flex-wrap: wrap; gap: 2px 0; align-items: center; min-height: 56px; padding: var(--ot-space-2) 0; cursor: pointer; }
.ots-frame .otl-option[open] { padding-bottom: var(--ot-space-4); }
.otl-option-words { flex: 1 1 8em; min-width: 0; overflow-wrap: anywhere; }
.ots-frame .otl-option-words > * { display: block; margin: 0; line-height: 1.35; }
.otl-option-words strong { font-size: var(--ot-text-md); font-weight: 650; }
.otl-option-worth { flex: none; padding-left: var(--ot-space-3); color: var(--ot-text-2); font-size: var(--ot-text-sm); font-weight: 600; font-variant-numeric: tabular-nums; }
.ots-frame .otl-options details.otl-any { margin: 0 0 calc(-1 * var(--ot-space-3)); }
.ots-frame .otl-options details.otl-any > summary { min-height: 52px; font-size: var(--ot-text-md); font-weight: 650; }
.ots-frame details.otl-alerts > summary h2 { flex: 1; margin: 0; }
.otl-alerts-on { color: var(--ot-good); font-weight: 650; }
.otl-weeks-ahead { margin: 0; }
:is(#app, .ots-frame) .otl-weeks-link { display: inline-flex; align-items: center; min-height: 44px; margin: 0; padding: 0; border: 0; background: none; color: inherit; font: inherit; font-weight: 600; cursor: pointer; }
.otl-weeks-link::after { content: ""; box-sizing: border-box; width: 7px; height: 7px; margin-left: 8px; border-right: 2px solid currentColor; border-bottom: 2px solid currentColor; transform: rotate(-45deg); }
`;
