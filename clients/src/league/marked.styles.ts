/** The "Done" button under a job and the lines marked jobs fold into (marked.tsx). */
export const MARKED_CSS = `
.otl-donebar { position: relative; z-index: 2; display: flex; justify-content: flex-end; flex-basis: 100%; }
.ots-frame .otl-donebar .otl-done, .ots-frame .otl-marked .otl-undo { min-height: 44px; min-width: 72px; width: auto; margin: 0; padding: 0 var(--ot-space-3); font-size: var(--ot-text-sm); }
.otl-marked { list-style: none; margin: 0; padding: 0; }
.otl-marked li { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); border-top: 1px solid var(--ot-line); padding-top: var(--ot-space-2); margin-top: var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-marked li > span { min-width: 0; overflow-wrap: anywhere; }
`;
