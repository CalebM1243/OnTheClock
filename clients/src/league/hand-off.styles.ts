/** The hand-off sheet (HandOff.tsx), over the styles of the leagues' sheet: the same from the
 * bottom on a phone, and in the middle of the window on a laptop. */
export const HAND_CSS = `
@media (min-width: 700px) {
  html:has(.otl-hand[open]) { overflow: hidden; }
  .otl-sheet.otl-hand { position: fixed; inset: 0; margin: auto; max-height: min(88vh, 720px); }
  .otl-hand::backdrop { background: rgb(0 0 0 / .55); }
  .otl-hand .otl-sheet-head { display: flex; align-items: center; justify-content: space-between; padding: var(--ot-space-4) var(--ot-space-3) 0 var(--ot-space-4); }
  .otl-hand .otl-sheet-grab { display: none; }
}
.ots-frame .otl-hand-lines { display: flex; flex-direction: column; gap: var(--ot-space-3); margin: 0; padding: 0; list-style: none; }
.otl-hand-lines li { display: flex; gap: var(--ot-space-3); align-items: flex-start; }
.otl-hand-lines small { display: block; color: var(--ot-muted); font-size: var(--ot-text-base); }
.otl-hand-mark { display: grid; flex: none; place-items: center; width: 28px; height: 28px; border: 1px solid var(--ot-line-strong); border-radius: 50%; font-variant-numeric: tabular-nums; }
.otl-hand-lines li[data-state="done"] .otl-hand-mark { border-color: var(--ot-good); color: var(--ot-good); }
.otl-hand-lines li[data-state="gone"] { color: var(--ot-muted); }
.ots-frame .otl-hand-words { margin: var(--ot-space-4) 0 0; font-weight: 600; }
.ots-frame .otl-hand-words:empty { margin: 0; }
.ots-frame .otl-set-note { margin: var(--ot-space-3) 0 0; color: var(--ot-muted); }
.otl-set > .ot-btn { margin-top: var(--ot-space-4); }
.otl-set-ask { margin-top: var(--ot-space-4); padding: var(--ot-space-4); border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); }
.ots-frame .otl-set-ask h3 { margin: 0 0 var(--ot-space-2); }
.ots-frame .otl-set-moves { margin: 0 0 var(--ot-space-3); padding-left: 1.2em; }
.otl-hand-buttons { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); margin-top: var(--ot-space-4); }
.otl-hand-buttons textarea { width: 100%; }
@media (max-width: 480px) { .otl-hand-buttons .ot-btn { width: 100%; } }
`;
