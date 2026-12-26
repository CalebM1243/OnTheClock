import { TWO_FROM } from "../site/wide";

/** The report page's own styles, over the shared site look and the stats page's. */
export const PROBLEM_CSS = `
/* The frame is as wide as every other page's (#1308), so the header and the footer stay
   where they are on the way here; the form keeps a readable width. */
.ots-frame > :not(.ots-header, .ot-sitefoot) { max-width: 680px; }
.otp-form { display: flex; flex-direction: column; gap: var(--ot-space-4); padding: 0; margin: 0; max-width: none; }
.otp-form label { display: flex; flex-direction: column; gap: var(--ot-space-1); font-weight: 600; }
.otp-kind { display: flex; flex-direction: column; gap: var(--ot-space-2); border: 0; padding: 0; margin: 0; min-width: 0; }
.otp-kind legend { padding: 0; font-weight: 600; color: var(--ot-text-2); font-size: var(--ot-text-sm); margin-bottom: var(--ot-space-1); }
@media (max-width: 520px) { .otp-kind .ot-seg { display: grid; grid-template-columns: repeat(auto-fit, minmax(max(28%, 5.8 * var(--ot-text-sm)), 1fr)); align-self: stretch; } .otp-kind .ot-seg > * { white-space: normal; } }
.otp-text { min-height: 9em; padding: var(--ot-space-3); resize: vertical; width: 100%; line-height: 1.45; }
.ots-frame .otp-form textarea.otp-text { padding: var(--ot-space-3); }
:is(#app, .ots-frame) .otp-form textarea.otp-text { max-width: 100%; }
.otp-hint { display: flex; justify-content: space-between; gap: var(--ot-space-3); flex-wrap: wrap; color: var(--ot-muted); font-size: var(--ot-text-base); margin: 0; }
.otp-count { font-variant-numeric: tabular-nums; }
.otp-tick { flex-direction: row !important; align-items: flex-start; gap: var(--ot-space-3) !important; font-weight: 400 !important; color: var(--ot-text-2); min-height: 44px; align-items: center; }
.otp-tick input { flex: none; }
.otp-sent h2 { font: 600 var(--ot-text-md)/1.4 var(--ot-font); margin: 0 0 var(--ot-space-2); }
.otp-facts { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: var(--ot-space-1) var(--ot-space-4); margin: 0; font-size: var(--ot-text-sm); }
.otp-facts dt { color: var(--ot-muted); }
.otp-facts dd { margin: 0; overflow-wrap: anywhere; }
@media (max-width: 400px) { .otp-facts { grid-template-columns: minmax(0, 1fr); gap: 2px; } .otp-facts dd { margin-bottom: var(--ot-space-2); } }
.otp-problem { color: var(--ot-bad); margin: 0; }
.otp-thanks { margin: 0; }
.otp-thanks:focus { outline: none; }
.otp-actions a { display: inline-flex; align-items: center; min-height: var(--ot-control); }
.otp-thanks:empty { display: none; }
.otp-mine { list-style: none; margin: 0; padding: 0; }
.otp-mine li { padding: var(--ot-space-3) 0; border-top: 1px solid var(--ot-line); }
.otp-mine li:first-child { border-top: 0; padding-top: 0; }
.otp-mine li:last-child { padding-bottom: 0; }
.otp-mine-state { display: flex; justify-content: space-between; gap: var(--ot-space-3); margin: 0 0 var(--ot-space-1); color: var(--ot-muted); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otp-mine-state [data-done="true"] { color: var(--ot-good); font-weight: 600; }
.otp-mine-text { margin: 0; overflow-wrap: anywhere; white-space: pre-wrap; }
.otp-actions { display: flex; gap: var(--ot-space-3); align-items: center; flex-wrap: wrap; }
@media ${TWO_FROM} {
  /* What is sent stands beside what is written. */
  .ots-frame > .ots-card { max-width: 1040px; }
  .otp-form { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); column-gap: var(--ot-space-8); align-items: start; }
  .otp-form > * { grid-column: 1; }
  .otp-form > .otp-sent { grid-area: 1 / 2 / span 4; }
}
`;
