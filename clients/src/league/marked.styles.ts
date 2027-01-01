/** The round check on a job that marks it done, in the row's own room, and the lines marked jobs fold into (marked.tsx).
 * Under the pointer only the circle fills: the 44 px around it reaches over the line above. */
export const MARKED_CSS = `
.otl-donebar { position: relative; z-index: 2; height: 0; flex-basis: 100%; }
/* Inside a row that opens its tab, without the gap a line of its own would add. */
.otl-job > .otl-donebar { margin-top: -6px; }
.ots-frame .otl-donebar .otl-done { position: absolute; right: -8px; bottom: -6px; display: grid; place-items: center; width: 44px; min-width: 0; height: 44px; min-height: 44px; margin: 0; padding: 0; border: 0; background: transparent; box-shadow: none; }
.ots-frame .otl-donebar .otl-done:hover { background: transparent; }
.otl-done:hover > span { background: var(--ot-btn-hover); }
.otl-done > span { display: grid; place-items: center; box-sizing: border-box; width: 28px; height: 28px; border: 1.5px solid var(--ot-line-strong); border-radius: 50%; color: var(--ot-text); }
li:has(.otl-donebar) .otl-job-detail, li:has(.otl-donebar) .otl-job-by, :has(> .otl-donebar) > p, li:has(.otl-donebar) .otl-job-tags { padding-right: 40px; }
li:has(.otl-donebar) .otl-brief:not(:has(.otl-job-by)) { min-height: 72px; align-content: start; }
.ots-frame .otl-marked .otl-undo { min-height: 44px; min-width: 44px; width: auto; margin: 0 -12px 0 auto; padding: 0 12px; border-color: transparent; background: transparent; box-shadow: none; color: var(--ot-link); font-size: var(--ot-text-sm); }
.ots-frame .otl-marked .otl-undo:hover { background: var(--ot-btn-hover); }
.otl-marked { list-style: none; margin: 0; padding: 0; }
.otl-marked li { display: flex; align-items: center; min-height: 60px; border-top: 1px solid var(--ot-line); }
/* In a card of their own there is nothing above to be parted from. */
.otl-marked:first-child li:first-child { border-top: 0; }
.otl-marked .op-lead { flex: none; }
.otl-marked-words { min-width: 0; overflow-wrap: anywhere; line-height: 1.35; }
.otl-marked-words b { display: block; font-weight: 600; }
.otl-marked-words small { display: flex; align-items: center; gap: 4px; font-size: var(--ot-text-sm); color: var(--ot-good); }
/* Every job marked: as large as the jobs were. */
.otl-alldone { display: flex; align-items: center; gap: var(--ot-space-3); padding-block: var(--ot-space-2) var(--ot-space-3); }
.ots-card .otl-alldone p { margin: 0; color: var(--ot-text-2); }
.otl-alldone strong { display: block; font-family: var(--ot-font-head); font-size: var(--ot-text-xl); line-height: 1.15; color: var(--ot-text); }
@media (prefers-reduced-motion: no-preference) {
  .otl-marked li[data-fresh="true"] { animation: otl-took .2s ease-out; }
  .otl-marked li[data-fresh="true"] small svg { animation: otl-check .28s cubic-bezier(.2, .9, .3, 1.4) .06s backwards; }
}
@keyframes otl-took { from { opacity: 0; transform: translateY(-6px); } }
@keyframes otl-check { from { opacity: 0; transform: scale(.3); } }
`;
