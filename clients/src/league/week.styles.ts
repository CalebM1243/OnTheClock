/** The styles of the This week tab: the matchup card, the job rows, the sureness fold and, from
 * 900 px wide, the two columns. */
export const WEEK_CSS = `
.otl-weekpage, .otl-weekmain { display: flex; flex-direction: column; gap: var(--ot-space-4); min-width: 0; }
.otl-weekbest { display: none; }
@media (min-width: 900px) {
  .otl-weekpage[data-wide="true"] { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); align-items: start; }
  .otl-weekbest { display: block; }
}
.otl-match { display: flex; flex-direction: column; gap: var(--ot-space-1); }
.otl-match p, .otl-match h2 { margin: 0; }
.otl-match-head { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); }
.otl-msides { display: flex; align-items: baseline; gap: var(--ot-space-3); min-width: 0; }
.otl-mside { display: flex; flex-direction: column; min-width: 0; flex: 1 1 0; }
.otl-mside:last-child:not(:first-child) { text-align: right; align-items: flex-end; }
.otl-mside-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 100%; font-weight: 600; }
.otl-mside-pts { font-size: var(--ot-text-xl); line-height: 1.1; font-weight: 800; font-variant-numeric: tabular-nums; }
.otl-mside[data-you="false"] .otl-mside-pts { color: var(--ot-text-2); }
.otl-chance { display: flex; height: 10px; border-radius: var(--ot-radius-sm); background: var(--ot-raised); overflow: hidden; }
.otl-chance-now { display: block; height: 100%; background: var(--ot-text-2); }
.otl-chance-gain { display: block; height: 100%; background: var(--ot-good); }
.otl-jobs { list-style: none; margin: 0; padding: 0; }
.otl-jobs li + li { border-top: 1px solid var(--ot-line); }
.ots-frame .otl-job { display: flex; align-items: flex-start; gap: var(--ot-space-3); width: 100%; min-height: 48px; padding: var(--ot-space-3) 0; box-sizing: border-box; border: 0; background: transparent; color: var(--ot-text); font: inherit; text-align: left; white-space: normal; cursor: pointer; }
.otl-job-main { display: flex; flex-direction: column; flex: 1 1 0; min-width: 0; }
.otl-job-title { font-weight: 700; overflow-wrap: anywhere; }
.otl-job-status { color: var(--ot-bad); }
.otl-job-detail, .otl-job-by, .otl-job-span, .otl-match-week, .otl-vs { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-job-right { display: flex; flex-direction: column; align-items: flex-end; flex: none; }
.otl-job-pts { font-weight: 700; white-space: nowrap; font-variant-numeric: tabular-nums; }
.otl-sure-fold { font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.otl-sure-fold .otl-sure { margin: 0 0 var(--ot-space-2); }
`;
