/** The Trade analyzer tab's own styles (after the league page's shared ones). */
export const ANALYZER_CSS = `
.otl-trade-cols { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px; }
@media (max-width: 640px) { .otl-trade-cols { grid-template-columns: minmax(0, 1fr); } }
.otl-trade-team { min-width: 0; display: flex; flex-direction: column; gap: var(--ot-space-3); align-self: start; }
.otl-team-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: end; gap: var(--ot-space-2); }
.otl-team-head h2 { margin: 0; }
.otl-team-head .otl-pick { flex: 1 1 12em; max-width: 320px; }
.otl-chosen { list-style: none; margin: 0; padding: 0; }
.otl-chosen li { display: grid; grid-template-columns: auto 1fr auto auto; gap: 10px; align-items: center; min-height: 60px; }
.otl-chosen li + li { border-top: 1px solid var(--ot-line); }
.otl-remove { display: inline-flex; align-items: center; justify-content: center; min-width: 44px; padding: 0; }
.otl-add, .otl-done { align-self: flex-start; }
.otl-roster { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-analyzer { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-how summary { cursor: pointer; min-height: 44px; display: flex; align-items: center; font-weight: 600; }
.otl-verdict { display: flex; flex-direction: column; gap: 2px; margin: 0 0 var(--ot-space-3); }
.otl-verdict strong { font-size: var(--ot-text-md); }
.otl-verdict-num { font-size: var(--ot-text-display); font-weight: 800; line-height: 1.1; font-variant-numeric: tabular-nums; }
.otl-trade-players { list-style: none; margin: 0; padding: 0; max-height: 420px; overflow-y: auto; }
.otl-trade-players label { display: grid; grid-template-columns: auto 1fr auto; gap: 10px; align-items: center; min-height: 44px; padding: 4px 6px; border-radius: var(--ot-radius-md); cursor: pointer; }
.otl-trade-players label:hover { background: var(--ot-raised); }
.otl-trade-players input { width: 20px; height: 20px; accent-color: var(--ot-accent-mark); }
.otl-trade-players input:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otl-trade-name { display: flex; flex-wrap: wrap; gap: 2px 8px; align-items: baseline; }
.otl-trade-meta { color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 400; }
.otl-trade-pts { font-variant-numeric: tabular-nums; color: var(--ot-text-2); }
.otl-analyze { margin-top: 14px; min-height: 44px; padding: 0 20px; border-radius: var(--ot-radius-md); border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
.otl-find-offers { display: inline-flex; align-items: center; box-sizing: border-box; line-height: 1.2; margin: 0 0 6px 36px; min-height: 44px; padding: 0 14px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-accent-mark); background: transparent; color: var(--ot-link); font: inherit; font-weight: 600; cursor: pointer; }
.otl-find-offers[aria-pressed="true"] { background: var(--ot-raised); }
.otl-find-offers:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otl-analyze:disabled { background: var(--ot-raised); color: var(--ot-muted); cursor: not-allowed; }
.otl-analyze:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otl-mark { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.otl-small { min-height: 44px; padding: 0 14px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line); background: var(--ot-raised); color: inherit; font: inherit; cursor: pointer; }
.otl-small:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otl-offers { margin-top: 18px; }
.otl-ideas { list-style: none; margin: 12px 0; padding: 0; display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; }
.otl-trade-side { padding: 14px; border-radius: var(--ot-radius-lg); background: var(--ot-inset); border: 1px solid transparent; min-width: 0; overflow-wrap: anywhere; }
.otl-trade-side h3 { margin: 0 0 8px; font-size: var(--ot-text-md); }
.ots-card .otl-trade-side p { margin: 0 0 8px; }
.ots-card .otl-trade-delta { font-size: var(--ot-text-xl); font-weight: 800; font-variant-numeric: tabular-nums; }
.otl-trade-side h4 { margin: 12px 0 4px; font-size: var(--ot-text-sm); }
.otl-starts { margin: 0; padding-left: 18px; }
.otl-weeks { list-style: none; margin: 0; padding: 0; }
.otl-weeks li { border-bottom: 1px solid var(--ot-raised); padding: 3px 0; display: grid; grid-template-columns: 64px 1fr 52px; gap: 8px; align-items: center; min-height: 24px; font-variant-numeric: tabular-nums; }
.otl-weeks .otl-wk-bye { grid-column: 2 / 4; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-week-bar { display: block; height: 10px; border-radius: var(--ot-radius-sm); background: var(--ot-raised); overflow: hidden; }
.otl-week-up, .otl-week-down { display: block; height: 100%; }
.otl-week-up { background: var(--ot-good); }
.otl-week-down { background: var(--ot-bad); }
.otl-wk-n { text-align: right; }
.otl-picked { margin: 0 0 6px; font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
@media (max-width: 640px) {
  .otl-trade-players { max-height: none; overflow: visible; }
  .otl-trade-players li:not(.otl-ticked) .otl-find-offers { display: none; }
  .otl-analyze-bar.otl-picking { position: sticky; bottom: 0; z-index: 2; padding: 10px 0; background: var(--ot-bg); border-top: 1px solid var(--ot-line); }
  .otl-trade-players li { scroll-margin-bottom: 140px; }
  .otl-analyze-bar .otl-analyze { margin-top: 0; width: 100%; }
}
@media (min-width: 641px) { .otl-picked { display: none; } }
.otl-tend { font-weight: 600; }
.otl-up { color: var(--ot-good); }
.otl-down { color: var(--ot-bad); }
.ots-card .otl-trade-confidence { margin: 0 0 14px; padding: 10px 12px; border-radius: var(--ot-radius-md); background: var(--ot-raised); color: var(--ot-text); font-size: var(--ot-text-base); }
`;
