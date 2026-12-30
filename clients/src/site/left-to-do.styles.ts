/** The "left to do" rows, brought by the list itself (LeftToDo), so the League page before a
 * draft shows them as the Draft page does. The Draft page's own styles (lobby.styles) have the
 * row rules too, for the other drafts listed there: keep the two alike. A draft order nobody
 * has set is said once: the list's note stands in for the card's line. */
export const LEFT_CSS = `
.otd-left-head { display: flex; align-items: baseline; justify-content: space-between; gap: var(--ot-space-3); }
.ots-card .otd-left-head h2, .otd-others h2 { margin: 0; font-size: var(--ot-text-lg); }
.otd-left-head a { display: inline-flex; align-items: center; min-height: var(--ot-control); margin: -10px 0 0; font-size: var(--ot-text-sm); font-weight: 600; }
.otd-rows { list-style: none; margin: var(--ot-space-1) 0 calc(-1 * var(--ot-space-2)); padding: 0; }
.otd-rows li { position: relative; display: flex; align-items: center; gap: var(--ot-space-3); min-height: 52px; padding: var(--ot-space-1) 0; box-sizing: border-box; color: var(--ot-text); font-size: var(--ot-text-base); line-height: 1.35; }
.otd-rows li + li { border-top: 1px solid var(--ot-line); }
.otd-rows li > .ots-icon { flex: none; color: var(--ot-muted); }
.otd-rows li > .otd-mark { color: var(--ot-muted); } .otd-rows li[data-mark="warn"] > .otd-mark { color: var(--ot-warn); } .otd-rows li[data-mark="done"] > .otd-mark { color: var(--ot-good); }
.otd-mark { flex: none; display: inline-flex; }
.otd-rows a, .otd-setup .otd-rows button { flex: 1 1 0; min-width: 0; height: auto; padding: 0; border: 0; border-radius: 0; background: none; box-shadow: none; color: var(--ot-text); font: inherit; font-weight: 600; text-align: left; text-decoration: none; overflow-wrap: anywhere; }
.otd-rows a, .otd-setup .otd-rows button { display: flex; flex-direction: column; align-items: flex-start; justify-content: center; gap: 0; min-height: var(--ot-control); }
.otd-rows li:has(small) { padding: var(--ot-space-2) 0; }
.otd-rows small { display: block; line-height: 1.35; color: var(--ot-muted); font-weight: 400; margin-top: 2px; font-size: var(--ot-text-sm); }
.otd-rows a::after, .otd-rows button::after { content: ""; position: absolute; inset: 0; border-radius: var(--ot-radius-sm); }
.otd-rows li:hover a, .otd-rows li:hover button { text-decoration: underline; }
.otd-rows :is(a, button):focus-visible { outline: none; }
.otd-rows li[data-mark="note"] { min-height: 0; } .otd-rows li > small { margin: 0; }
.otd-rows :is(a, button):focus-visible::after { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.otd-done-list { margin-top: var(--ot-space-3); color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otd-done-list summary { min-height: var(--ot-control); display: flex; align-items: center; cursor: pointer; }
.otd-done-list ul { list-style: none; margin: 0; padding: 0; }
.otd-done-list li { padding: 2px 0; }
.otd-also { display: flex; flex-direction: column; flex: 1 1 0; min-width: 0; }
.otd-rows .otd-also a { flex: none; justify-content: flex-end; }
.otd-rows li > small a, .otd-done-list li a { display: inline; min-height: 0; color: var(--ot-link); }
.otd-rows li > small a { position: relative; z-index: 1; display: inline-block; padding: 12px 0; margin: -12px 0; }
.otd-rows li > small a::after { content: none; }
.ots-ready-remind { border-top: 1px solid var(--ot-line); margin-top: var(--ot-space-2); padding-top: var(--ot-space-2); }
/* On the Draft page a label stands over its field (.otd-setup label): not this one. */
.ots-ready-remind .ots-ready-tap { display: flex; flex-direction: row; align-items: center; gap: var(--ot-space-3); min-height: 44px; font-weight: 700; }
.ots-ready-remind input { width: 22px; height: 22px; flex: none; margin: 0; accent-color: var(--ot-accent-mark); }
.ots-ready-remind input[aria-disabled="true"] { opacity: 0.6; }
.ots-ready-remind p { margin: 0 0 var(--ot-space-2); }
.ots-ready-remind .ots-ready-hint { margin-top: calc(-1 * var(--ot-space-2)); padding-left: calc(22px + var(--ot-space-3)); font-size: var(--ot-text-sm); color: var(--ot-muted); }
:is(.otd-lobby, .otl-predraft):has(li[data-mark="note"]) :is(.otd-spot[data-unset], .otl-unset) { display: none; }
`;

/** Above the page's form rather than in the lobby: the room the form's line had. */
export const LOOSE_CSS = `.otd-left { margin-bottom: var(--ot-space-3); }`;
