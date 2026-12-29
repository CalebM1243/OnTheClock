/** The person's own notes on leaguemates, wherever they are written or read. */
export const MATES_CSS = `
.omn { display: flex; flex-direction: column; align-items: flex-start; gap: var(--ot-space-2); min-width: 0; }
.omn :is(h3, h4, p) { margin: 0; }
.omn-marks { display: flex; flex-wrap: wrap; gap: var(--ot-space-1) var(--ot-space-2); margin: 0; padding: 0; list-style: none; font-size: var(--ot-text-sm); }
.omn-marks li { padding: 2px 10px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-pill); }
.omn-words { max-width: 100%; overflow-wrap: anywhere; white-space: pre-line; }
.omn :is(textarea, select, input) { box-sizing: border-box; width: 100%; min-height: var(--ot-control); padding: 10px 12px; border: 1px solid var(--ot-field); border-radius: var(--ot-radius-md); background: var(--ot-inset); color: var(--ot-text); font: inherit; font-size: var(--ot-text-md); }
.omn-buttons { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.omn-asked > ul { margin: var(--ot-space-3) 0 0; padding: 0; list-style: none; }
.omn-asked li.omn { padding: var(--ot-space-4) 0; border-top: 1px solid var(--ot-line); }
`;
