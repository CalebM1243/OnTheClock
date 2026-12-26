/** The round check on a job that marks it done, in the row's own room, and the lines marked jobs fold into (marked.tsx). */
export const MARKED_CSS = `
.otl-donebar { position: relative; z-index: 2; height: 0; flex-basis: 100%; }
/* Inside a row that opens its tab, without the gap a line of its own would add. */
.otl-job > .otl-donebar { margin-top: -6px; }
.ots-frame .otl-donebar .otl-done { position: absolute; right: -8px; bottom: -6px; display: grid; place-items: center; width: 44px; min-width: 0; height: 44px; min-height: 44px; margin: 0; padding: 0; border: 0; background: transparent; box-shadow: none; }
/* The pointer fills the circle only: the 44 px around it reaches over the line above. */
.ots-frame .otl-donebar .otl-done:hover { background: transparent; }
@media (hover: hover) { .otl-done:hover > span { background: var(--ot-btn-hover); border-color: var(--ot-muted); } }
.otl-done > span { display: grid; place-items: center; box-sizing: border-box; width: 28px; height: 28px; border: 1.5px solid var(--ot-line-strong); border-radius: 50%; color: var(--ot-text); }
li:has(.otl-donebar) .otl-job-detail, li:has(.otl-donebar) .otl-job-by, :has(> .otl-donebar) > p, li:has(.otl-donebar) .otl-job-tags { padding-right: 40px; }
li:has(.otl-donebar) .otl-brief:not(:has(.otl-job-by)) { min-height: 72px; align-content: start; }
.ots-frame .otl-marked .otl-undo { min-height: 44px; min-width: 72px; width: auto; margin: 0; padding: 0 var(--ot-space-3); font-size: var(--ot-text-sm); }
.otl-marked { list-style: none; margin: 0; padding: 0; }
.otl-marked li { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); border-top: 1px solid var(--ot-line); padding-top: var(--ot-space-2); margin-top: var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-marked li > span { min-width: 0; overflow-wrap: anywhere; }
`;
