/** "Prizes": one row a prize (name and amount, then who), and the form. */
export const PRIZES_CSS = `
.otpz-rows, .otpz-totals { margin: var(--ot-space-3) 0 0; padding: 0; list-style: none; }
.otpz-rows { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 232px), 1fr)); gap: var(--ot-space-3); }
.otpz-rows li { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-content: start; align-items: center; gap: var(--ot-space-2); padding: var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: var(--ot-raised); }
.otpz-what { grid-column: 1 / 3; font-weight: 700; min-width: 0; overflow-wrap: anywhere; }
.otpz-rows b { grid-column: 3; font-size: var(--ot-text-xl); font-variant-numeric: tabular-nums; }
.otpz-totals b { font-variant-numeric: tabular-nums; }
.otpz-discs { display: flex; gap: var(--ot-space-1); }
.otpz-who { grid-column: 1 / -1; min-width: 0; overflow-wrap: anywhere; }
.otpz-discs + .otpz-who { grid-column: 2 / -1; }
.otpz-rows [data-open] { background: transparent; }
.otpz-rows [data-open] .otpz-who { color: var(--ot-text-2); }
.otpz-sums { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr)); gap: 0 var(--ot-space-5); margin-top: var(--ot-space-4); }
.otpz-totals li { display: flex; align-items: center; gap: var(--ot-space-2); min-height: 40px; }
.otpz-name { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.otpz-money { margin: var(--ot-space-1) 0 0; }
.otpz-form { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr)); align-items: start; gap: 0 var(--ot-space-5); }
.otpz-form > p, .otpz-form > .otpz-actions { grid-column: 1 / -1; }
.otpz-form fieldset { margin: var(--ot-space-4) 0 0; padding: 0; border: 0; min-width: 0; }
.otpz-form legend { font-weight: 700; padding: 0; margin: 0 0 var(--ot-space-2); }
.otpz-field { display: flex; justify-content: space-between; align-items: center; gap: var(--ot-space-3); min-height: 44px; }
.otpz-field + .otpz-field, .otpz-field + .otpz-paid { margin-top: var(--ot-space-2); }
.otpz-field input, .otpz-field select { min-height: 44px; min-width: 0; width: 8rem; max-width: 55%; box-sizing: border-box; font-size: var(--ot-text-lg); }
.otpz-finish select { width: 14rem; max-width: 64%; }
.otpz-paid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 140px), 1fr)); gap: 0 var(--ot-space-2); }
.otpz-check { display: flex; align-items: center; gap: var(--ot-space-2); min-height: 44px; overflow-wrap: anywhere; }
.otpz-actions { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); margin-top: var(--ot-space-4); }
.otpz-actions .ot-btn { flex: 1 0 auto; max-width: 100%; white-space: normal; }
@media (min-width: 900px) { .otpz-actions .ot-btn { flex-grow: 0; } }
.otpz textarea { width: 100%; box-sizing: border-box; margin-top: var(--ot-space-2); }
`;
