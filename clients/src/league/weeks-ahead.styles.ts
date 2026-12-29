/** The "Weeks ahead" page's own styles (league/WeeksAhead.tsx): a tile a week, one column on
 * a phone. `dense` lets later tiles fill the row an opened lineup stands under. */
export const WEEKS_AHEAD_CSS = `
.ots-card .otl-wk-answer { margin: 0; font-size: var(--ot-text-lg); line-height: 1.4; }
.otl-wk-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 10rem), 1fr)); grid-auto-flow: row dense; gap: var(--ot-space-3); list-style: none; margin: var(--ot-space-3) 0; padding: 0; }
.otl-wk-tile { position: relative; display: flex; flex-direction: column; gap: var(--ot-space-2); min-width: 0; padding: var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); }
.otl-wk-tile.otl-wk-thin { border-color: var(--ot-text); box-shadow: inset 0 0 0 1px var(--ot-text); }
.otl-wk-tile:has(.otl-wk-press[aria-expanded="true"]) { background: var(--ot-inset); }
:is(#app, .ots-frame) .otl-wk-press { display: flex; flex-direction: column; align-items: flex-start; gap: var(--ot-space-1); min-height: 44px; margin: 0; padding: 0; border: 0; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.otl-wk-press::after { content: ""; position: absolute; inset: 0; border-radius: var(--ot-radius-md); }
.otl-wk-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--ot-space-1) var(--ot-space-2); }
.otl-wk-head strong { white-space: nowrap; }
.otl-wk-date, .otl-wk-under, .otl-wk-pos { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-wk-mark { padding: 0 6px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-sm); font-size: var(--ot-text-xs); font-weight: 600; white-space: nowrap; }
.otl-wk-points { font-size: var(--ot-text-xl); font-weight: 700; font-variant-numeric: tabular-nums; line-height: 1.2; }
.otl-wk-byes > span { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 600; }
.otl-wk-byes ul { list-style: none; margin: 0; padding: 0; }
.otl-wk-byes li { position: relative; z-index: 1; display: flex; align-items: center; gap: var(--ot-space-2); min-height: 44px; font-size: var(--ot-text-sm); }
.otl-wk-spots { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); margin: 0; }
.otl-wk-open { padding: 1px 7px; border-radius: var(--ot-radius-sm); background: var(--ot-bad-bg); color: var(--ot-text); font-size: var(--ot-text-xs); font-weight: 600; white-space: nowrap; }
.otl-wk-run { display: none; }
.otl-wk-lineup { grid-column: 1 / -1; padding: var(--ot-space-3); border-radius: var(--ot-radius-md); background: var(--ot-inset); }
.otl-wk-lineup h3 { margin: 0; font-size: var(--ot-text-sm); }
.otl-wk-seats { list-style: none; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 17em), 1fr)); column-gap: var(--ot-space-5); margin: 0; padding: 0; }
/* Larger text on a narrow phone: the name takes a line of its own before it is squeezed. */
.otl-wk-seats li { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); min-height: 44px; }
.otl-wk-slot { min-width: 3.2em; color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 600; }
.otl-wk-who { display: flex; flex: 1 1 7em; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otl-wk-byes .otl-wk-who { flex-basis: 0; }
.otl-wk-seats b { margin-left: auto; font-variant-numeric: tabular-nums; font-weight: 600; }
:is(#app, .ots-frame) .otl-wk-go { position: relative; z-index: 1; align-self: flex-start; display: inline-flex; align-items: center; min-height: 44px; margin: auto 0 0; padding: 0; border: 0; background: none; color: inherit; font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otl-wk-go::after { content: ""; box-sizing: border-box; width: 7px; height: 7px; margin-left: 8px; border-right: 2px solid currentColor; border-bottom: 2px solid currentColor; transform: rotate(-45deg); }
@media (max-width: 640px) {
  .otl-wk-list { grid-template-columns: minmax(0, 1fr); }
  .otl-wk-tile.otl-wk-folded { display: none; }
  .otl-wk-run { display: block; }
  :is(#app, .ots-frame) .otl-wk-run button { display: flex; flex-wrap: wrap; white-space: normal; overflow-wrap: anywhere; align-items: center; gap: var(--ot-space-2); width: 100%; min-height: 44px; margin: 0; padding: 0 var(--ot-space-3); border: 1px dashed var(--ot-line); border-radius: var(--ot-radius-md); background: none; color: var(--ot-muted); font: inherit; font-size: var(--ot-text-sm); text-align: left; cursor: pointer; }
}
`;
