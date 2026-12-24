var e=`
#app { height: auto; display: block; }
.otb-links { display: flex; gap: var(--ot-space-4); }
.otl-form { display: grid; gap: var(--ot-space-3); grid-template-columns: 1fr 1fr auto; align-items: end; }
@media (max-width: 640px) { .otl-form { grid-template-columns: 1fr; } }
.otl-form label, .otl-pick { display: flex; flex-direction: column; gap: var(--ot-space-1); }
/* WebKit otherwise sizes a list to its longest option, past the edge of a phone. */
.otl-pick select { width: 100%; max-width: 100%; contain: paint; }
.otl-form button { min-height: var(--ot-control); padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-accent); background: var(--ot-accent); color: var(--ot-accent-ink); font-weight: 700; }
.otl-form button:hover:not(:disabled) { background: #ffc14d; }
.otl-refresh { display: inline-flex; align-items: center; justify-content: center; min-height: 40px; padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-raised); color: var(--ot-text); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-refresh:hover:not(:disabled) { border-color: var(--ot-muted); }
.otl-refresh:disabled { color: var(--ot-muted); border-color: var(--ot-line); }
/* Busy while saving, but still focusable: see hold() in PhoneAlerts.tsx. */
.ots-frame .ot-btn[aria-disabled="true"], .ots-frame .otl-refresh[aria-disabled="true"] { background: var(--ot-raised); border-color: var(--ot-line); color: var(--ot-muted); cursor: not-allowed; }
.ots-frame .otl-watch input[aria-disabled="true"] { cursor: not-allowed; opacity: 0.6; }
.ots-frame h2[tabindex="-1"]:focus { outline: none; }
.otl-age { color: var(--ot-muted); font-size: var(--ot-text-sm); display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2) var(--ot-space-3); }
.otl-age .otl-refresh { margin-left: auto; }
.otl-moves { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-move { display: grid; grid-template-columns: 1fr auto; gap: var(--ot-space-1) var(--ot-space-3); padding: var(--ot-space-3) var(--ot-space-4); border-radius: var(--ot-radius-md); background: var(--ot-inset); border: 1px solid var(--ot-line); }
.otl-move strong { font-size: var(--ot-text-base); }
.otl-gain { color: var(--ot-accent); font-weight: 700; font-variant-numeric: tabular-nums; text-align: right; }
.otl-why { color: var(--ot-muted); font-size: var(--ot-text-sm); grid-column: 1 / -1; }
.otl-news { color: var(--ot-muted); font-size: var(--ot-text-sm); grid-column: 1 / -1; }
.ots-card .otl-window { color: var(--ot-accent-text); font-size: var(--ot-text-sm); margin: var(--ot-space-2) 0 var(--ot-space-3); }
.ots-frame .otl-table { display: table; width: 100%; margin: 0; border-collapse: collapse; font-size: var(--ot-text-sm); }
.ots-frame .otl-table th, .ots-frame .otl-table td { padding: var(--ot-space-2); white-space: normal; vertical-align: middle; }
.ots-frame .otl-table th:first-child, .ots-frame .otl-table td:first-child { padding-left: 0; }
.ots-frame .otl-table th:not(:first-child), .ots-frame .otl-table td.num { text-align: right; font-variant-numeric: tabular-nums; }
@media (max-width: 480px) {
  .otl-table { font-size: 13px; }
  .ots-frame .otl-table th, .ots-frame .otl-table td { padding: 6px 4px; overflow-wrap: break-word; }
  /* Words stay whole, apart from a long name in the first column: "anywhere" on every
     cell let a column shrink until "Grade" read one letter per line. Small plain
     headings leave the columns room for that. */
  .ots-frame .otl-table th { letter-spacing: 0; text-transform: none; }
  .ots-frame .otl-table td:first-child { overflow-wrap: anywhere; }
  .ots-frame .otl-table td.num { overflow-wrap: normal; white-space: nowrap; }
  /* A table too wide even so sits in .otl-scroll and keeps every word whole. */
  .ots-frame .otl-scroll { overflow-x: auto; }
  .ots-frame .otl-scroll .otl-table td:first-child { overflow-wrap: break-word; }
}
.otl-tabs[data-more="right"] { mask-image: linear-gradient(to right, #000 calc(100% - 48px), transparent); }
.otl-tabs[data-more="left"] { mask-image: linear-gradient(to left, #000 calc(100% - 48px), transparent); }
.otl-tabs[data-more="left right"] { mask-image: linear-gradient(to right, transparent, #000 48px, #000 calc(100% - 48px), transparent); }
.otl-bar { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-bar-line { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); }
.otl-bar-text { display: flex; flex-direction: column; gap: 2px; margin: 0; min-width: 0; }
.otl-bar-text strong { font-size: var(--ot-text-base); overflow-wrap: anywhere; }
.otl-bar-text span { color: var(--ot-muted); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otl-bar-line .ot-btn { flex: none; }
.otl-chooser { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-find { display: grid; grid-template-columns: 1fr auto; gap: var(--ot-space-3); align-items: end; }
.otl-find label { display: flex; flex-direction: column; gap: var(--ot-space-1); min-width: 0; }
@media (max-width: 480px) { .otl-find { grid-template-columns: 1fr; } }
.otl-paste { padding-top: var(--ot-space-2); border-top: 1px solid var(--ot-line); }
.otl-leagues { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ots-frame .otl-leagues button { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; width: 100%; min-height: 48px; padding: var(--ot-space-2) var(--ot-space-4); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-inset); color: var(--ot-text); font: inherit; text-align: left; white-space: normal; cursor: pointer; }
.ots-frame .otl-leagues button[aria-pressed="true"] { border-color: var(--ot-accent); box-shadow: inset 0 0 0 1px var(--ot-accent); }
.otl-old-read { display: block; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 400; overflow-wrap: anywhere; }
.otl-league-name { font-weight: 600; max-width: 100%; overflow-wrap: anywhere; }
.otl-league-meta { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-frame .otl-more summary { display: flex; padding: 0; align-items: center; min-height: var(--ot-control); line-height: 1.4; color: var(--ot-muted); }
/* A closed fold at the end of a card: its 44 px tap row is mostly air, so the card's own
   bottom padding is all that is left under the words. */
.ots-card > .otl-more:last-child:not([open]) { margin-bottom: calc((var(--ot-control) - 1.4em) / -2); }
.ots-card .otl-more .otl-note { margin-top: 0; }
.otl-sure { margin: 0 0 var(--ot-space-3); font-size: var(--ot-text-sm); color: var(--ot-text-2); font-weight: 600; }
.otl-slow { color: var(--ot-muted); }
.otl-draft-links { display: flex; flex-wrap: wrap; gap: 0.75rem; }
.otl-stale p { color: var(--ot-text-2); }
.ots-status.otl-stale button { border: 1px solid var(--ot-line-strong); background: var(--ot-raised); color: var(--ot-text); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-hurt { color: var(--ot-bad); font-weight: 600; }
.otl-order { grid-column: 1 / -1; }
.ots-card .otl-note { color: var(--ot-muted); font-size: var(--ot-text-sm); margin: var(--ot-space-3) 0 0; }
.otl-tabs button { flex: 1 1 auto; padding: 0 var(--ot-space-1); }
.otl-menu { display: flex; flex-direction: column; gap: var(--ot-space-4); }
.otl-menu h2, .otl-menu h3 { margin: 0; }
.otl-menu h3 { color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-menu-group { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-menu ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.ots-frame .otl-menu button { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; width: 100%; min-height: var(--ot-control); padding: var(--ot-space-2) 0; box-sizing: border-box; border: 0; border-bottom: 1px solid var(--ot-line); border-radius: 0; white-space: normal; background: transparent; color: var(--ot-text); font: inherit; text-align: left; cursor: pointer; }
.otl-menu button span { overflow-wrap: anywhere; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-back { align-self: flex-start; }
.otl-week { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-week h2, .otl-week p { margin: 0; }
.otl-jobs { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ots-frame .otl-job { display: grid; grid-template-columns: 1fr auto; gap: 2px var(--ot-space-3); align-items: baseline; width: 100%; min-height: 48px; padding: var(--ot-space-2) var(--ot-space-4); box-sizing: border-box; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-inset); color: var(--ot-text); font: inherit; text-align: left; white-space: normal; cursor: pointer; }
.otl-job-text { font-weight: 600; overflow-wrap: anywhere; }
.otl-job-pts { color: var(--ot-accent); font-weight: 600; white-space: nowrap; }
.otl-job-by { grid-column: 1 / -1; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-odds-line { color: var(--ot-muted); }
.otl-odds-line strong { color: var(--ot-text); font-size: var(--ot-text-base); }
.otl-week-nothing { font-weight: 600; }
.otl-go { margin: var(--ot-space-3, 0.75rem) 0 0; }
.otl-go a { display: inline-block; text-decoration: none; }
.otl-missing { display: flex; flex-direction: column; gap: var(--ot-space-2); align-items: flex-start; }

.otl-whatsnew { position: sticky; bottom: env(safe-area-inset-bottom, 0px); z-index: 5; }
.otl-whatsnew-bar { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); padding: var(--ot-space-3); border-radius: var(--ot-radius-md); border: 2px solid var(--ot-bad); background: var(--ot-raised); }
.otl-whatsnew-bar p { margin: 0; flex: 1 1 14rem; font-weight: 700; overflow-wrap: anywhere; }
.otl-whatsnew-actions { display: flex; gap: var(--ot-space-2); }
.otl-whatsnew-actions .ot-btn { min-height: 44px; min-width: 44px; }
`;export{e as t};