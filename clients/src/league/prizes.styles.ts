/** "Prizes": one row a prize (name and amount, then who), and the form. */
export const PRIZES_CSS = `
.otpz-rows, .otpz-totals { margin: var(--ot-space-3) 0 0; padding: 0; list-style: none; }
.otpz-rows li { display: grid; grid-template-columns: 1fr auto; gap: 0 var(--ot-space-3); padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); }
.otpz-what { font-weight: 700; min-width: 0; overflow-wrap: anywhere; }
.otpz-rows b, .otpz-totals b { font-variant-numeric: tabular-nums; }
.otpz-who { grid-column: 1 / -1; min-width: 0; overflow-wrap: anywhere; }
.otpz-rows [data-open] .otpz-who { color: var(--ot-text-2); }
.otpz-totals li { display: flex; justify-content: space-between; gap: var(--ot-space-3); padding: var(--ot-space-1) 0; }
.otpz-totals span { min-width: 0; overflow-wrap: anywhere; }
.otpz-money { margin: var(--ot-space-1) 0 0; }
.otpz-form fieldset { margin: var(--ot-space-4) 0 0; padding: 0; border: 0; min-width: 0; }
.otpz-form legend { font-weight: 700; padding: 0; margin: 0 0 var(--ot-space-2); }
.otpz-field { display: flex; justify-content: space-between; align-items: center; gap: var(--ot-space-3); min-height: 44px; }
.otpz-field input, .otpz-field select { min-height: 44px; min-width: 0; width: 8rem; max-width: 55%; box-sizing: border-box; font-size: var(--ot-text-lg); }
.otpz-check { display: flex; align-items: center; gap: var(--ot-space-2); min-height: 44px; overflow-wrap: anywhere; }
.otpz-actions { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); margin-top: var(--ot-space-4); }
.otpz-actions .ot-btn { flex: 1 0 auto; max-width: 100%; white-space: normal; }
@media (min-width: 900px) { .otpz-actions .ot-btn { flex-grow: 0; } }
.otpz textarea { width: 100%; box-sizing: border-box; margin-top: var(--ot-space-2); }
`;
