/** The report page's own styles, over the shared site look and the stats page's. */
export const PROBLEM_CSS = `
.ots-frame { max-width: 680px; }
.otp-form { display: flex; flex-direction: column; gap: var(--ot-space-4); padding: 0; margin: 0; max-width: none; }
.otp-form label { display: flex; flex-direction: column; gap: var(--ot-space-1); font-weight: 600; }
.otp-kind { display: flex; flex-direction: column; gap: var(--ot-space-2); border: 0; padding: 0; margin: 0; min-width: 0; }
.otp-kind legend { padding: 0; font-weight: 600; color: var(--ot-text-2); font-size: var(--ot-text-sm); margin-bottom: var(--ot-space-1); }
.otp-text { min-height: 9em; padding: var(--ot-space-3); resize: vertical; width: 100%; line-height: 1.45; }
:where(.ots-frame) textarea.otp-text { padding: var(--ot-space-3); }
.otp-hint { display: flex; justify-content: space-between; gap: var(--ot-space-3); flex-wrap: wrap; color: var(--ot-muted); font-size: var(--ot-text-sm); margin: 0; }
.otp-count { font-variant-numeric: tabular-nums; }
.otp-tick { flex-direction: row !important; align-items: flex-start; gap: var(--ot-space-3) !important; font-weight: 400 !important; color: var(--ot-text-2); min-height: 44px; align-items: center; }
.otp-tick input { flex: none; }
.otp-sent h3 { margin: 0 0 var(--ot-space-2); }
.otp-facts { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: var(--ot-space-1) var(--ot-space-4); margin: 0; font-size: var(--ot-text-sm); }
.otp-facts dt { color: var(--ot-muted); }
.otp-facts dd { margin: 0; overflow-wrap: anywhere; }
@media (max-width: 400px) { .otp-facts { grid-template-columns: minmax(0, 1fr); gap: 2px; } .otp-facts dd { margin-bottom: var(--ot-space-2); } }
.otp-problem { color: var(--ot-bad); margin: 0; }
.otp-thanks { margin: 0; }
.otp-thanks:empty { display: none; }
.otp-actions { display: flex; gap: var(--ot-space-3); align-items: center; flex-wrap: wrap; }
`;
