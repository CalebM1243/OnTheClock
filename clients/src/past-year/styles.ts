/** Draft a past year (/app/past-year/). */
import { PHONE } from "../site/phone";

export const PAST_YEAR_CSS = `
.otp-sr { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
.otpy-note { color: var(--ot-muted); font-size: var(--ot-text-sm); margin: 0; }
.otpy-line { font-size: var(--ot-text-lg); font-weight: 650; margin: 0; }
.otpy-buttons { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.otpy-buttons:empty { display: none; }
.otpy-setup, .otpy-now, .otpy-week, .otpy-players { display: flex; flex-direction: column; gap: var(--ot-space-4); }
.otpy-now, .otpy-week { gap: var(--ot-space-3); }
.ots-frame .otpy-setup > * { margin: 0; }
.otpy-rows { display: flex; flex-wrap: wrap; gap: var(--ot-space-4) var(--ot-space-6); }
.otpy-row { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otpy-note a { display: inline-block; padding: 13px 0; margin: -13px 0; }
.ots-frame .otpy-row h2 { margin: 0; font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.otpy-go { align-self: flex-start; }
/* A phone shows the years, scoring and teams first: the button stays in reach over the bar. */
@media ${PHONE} { html:has(.ot-bar) .ots-frame .otpy-setup .otpy-go { position: sticky; bottom: calc(68px + env(safe-area-inset-bottom, 0px)); z-index: 3; align-self: stretch; } }
.otpy-before > summary { font-weight: 650; }
.otpy-before ul, .otpy-list, .otpy-team ul, .otpy-lineup ul, .otpy-others ul { list-style: none; margin: 0; padding: 0; }
.otpy-before li { display: grid; grid-template-columns: 4rem 6rem 1fr; padding: var(--ot-space-1) 0; font-variant-numeric: tabular-nums; }
.ots-frame .otpy-now h2, .ots-frame .otpy-week h2 { margin: 0; font-size: var(--ot-text-xl); }
.otpy-now h2:focus, .otpy-week h2:focus { outline: none; }
.otpy-since { margin: 0; color: var(--ot-text-2); }
.otpy-draft, .otpy-season, .otpy-end { display: grid; gap: var(--ot-space-4); }
.otpy-draft > *, .otpy-season > *, .otpy-end > * { min-width: 0; margin: 0; }
.otpy-draft:not([data-view="players"]) .otpy-players, .otpy-draft:not([data-view="team"]) .otpy-team, .otpy-draft:not([data-view="board"]) .otpy-board { display: none; }
.otpy-views { justify-self: start; }
/* The stats page makes tables blocks that scroll: the board scrolls in its own box. */
.ots-frame .otpy-board .otp-board-grid { display: table; overflow: visible; margin: 0; }
.otpy-find { display: flex; flex-wrap: wrap; gap: var(--ot-space-2) var(--ot-space-3); }
.ots-frame .otpy-find input { flex: 1 1 200px; }
.otpy-list li { display: flex; flex-wrap: wrap; align-items: center; gap: 0 var(--ot-space-3); border-top: 1px solid var(--ot-line); }
.otpy-list li:first-child { border-top: 0; }
.ots-frame .otpy-who { flex: 1 1 0; min-width: 0; display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); min-height: 60px; padding: var(--ot-space-2) 0; border: 0; border-radius: var(--ot-radius-sm); background: none; color: var(--ot-text); font: inherit; text-align: left; cursor: pointer; }
.otpy-usual { flex: none; display: flex; flex-direction: column; align-items: flex-end; color: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otpy-usual b { color: var(--ot-text); font-size: var(--ot-text-base); }
.otpy-facts { box-sizing: border-box; flex: 1 0 100%; min-width: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: var(--ot-space-3); margin: 0 0 var(--ot-space-3); padding: var(--ot-space-3); border-radius: var(--ot-radius-md); background: var(--ot-inset); }
.otpy-facts dt { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otpy-facts dd { margin: 0; font-size: var(--ot-text-lg); font-weight: 700; }
.otpy-team li, .otpy-lineup li { display: grid; grid-template-columns: 3.5rem 1fr auto; align-items: center; min-height: 44px; border-top: 1px solid var(--ot-line); }
.otpy-team li:first-child, .otpy-lineup li:first-child { border-top: 0; }
.otpy-spot { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 700; }
.otpy-empty, .otpy-bye { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otpy-man { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; overflow-wrap: anywhere; }
.otpy-man + .otpy-note { margin-top: var(--ot-space-2); }
.otpy-points { font-variant-numeric: tabular-nums; }
.otpy-score { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2) var(--ot-space-4); margin: 0 0 var(--ot-space-2); }
.otpy-score b { font: 700 var(--ot-text-title)/1 var(--ot-font-head); font-variant-numeric: tabular-nums; margin-left: var(--ot-space-1); }
.otpy-result { padding: 2px var(--ot-space-3); border-radius: var(--ot-radius-pill); background: var(--ot-raised); font-size: var(--ot-text-sm); font-weight: 700; }
.otpy-score[data-result="Won"] .otpy-result { background: var(--ot-text); color: var(--ot-bg); }
/* At large text the five columns are wider than a phone: the card scrolls, not the page. */
.otpy-table { min-width: 0; overflow-x: auto; }
.ots-frame .otpy-table table { display: table; }
.otpy-table th[scope="row"] { font-weight: 600; white-space: normal; }
.otpy-table tr[data-mine] > * { background: var(--ot-accent-bg); color: var(--ot-accent-text); font-weight: 700; }
.ots-frame .otpy-table :is(th, td) { vertical-align: middle; }
.otpy-table .otpy-note { margin-top: var(--ot-space-3); }
.otpy-table :is(th, td):last-child { text-align: right; }
.otpy-others li { display: grid; grid-template-columns: 1fr 1fr; gap: var(--ot-space-3); padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); font-variant-numeric: tabular-nums; }
.otpy-others li:first-child { border-top: 0; }
.otpy-picks { display: grid; gap: var(--ot-space-4); grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); }
.otpy-leave { align-self: flex-start; }
@media (max-width: 480px) { .otpy-table :is(th, td) { padding-inline: var(--ot-space-1); } }
@media (min-width: 900px) {
  .otpy-views { display: none; }
  .otpy-draft { grid-template-columns: minmax(0, 3fr) minmax(280px, 2fr); align-items: start; }
  .otpy-draft > *, .otpy-season > .otpy-week { grid-column: 1 / -1; }
  .otpy-draft > .otpy-players { grid-column: 1; display: flex !important; }
  .otpy-draft > .otpy-team { grid-column: 2; display: block !important; position: sticky; top: var(--ot-space-4); }
  .otpy-draft > .otpy-board { display: block !important; }
  .otpy-list { max-height: 62vh; overflow-y: auto; scrollbar-width: thin; padding-right: var(--ot-space-2); }
  .otpy-season { grid-template-columns: 1fr 1fr; grid-template-rows: auto auto 1fr; align-items: start; }
  .otpy-season > .otpy-table { grid-column: 2; grid-row: 2 / span 2; }
  .otpy-season > .otpy-lineup, .otpy-season > .otpy-others { grid-column: 1; }
}
`;
