/** The team names page's own styles, on the dashboard's and the stats page's. */
export const TEAM_NAMES_CSS = `
.ots-card.otn-card, .ots-card.otn-fold { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.ots-card.otn-fold:not([open]) { gap: 0; }
.ots-page .otn-card h2, .otn-fold h3 { margin: 0; font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.otn-card p, .otn-fold p { margin: 0; }
/* Room for the names, so the foot of the page does not show and then jump away. */
.otn-wait { min-height: 70vh; }
.otn-find { display: block; }
.otn-find > span { display: block; margin-bottom: var(--ot-space-1); }
:is(#app, .ots-frame) .otn-find input[type="search"], :is(#app, .ots-frame) .otn-find select { display: block; width: 100%; min-height: 44px; margin: 0; }
.otn-list { list-style: none; margin: 0; padding: 0; }
.otn-list:empty { display: none; }
.otn-row { display: flex; align-items: center; gap: var(--ot-space-2); border-top: 1px solid var(--ot-line); }
.otn-row:first-child { border-top: 0; }
.ots-frame .otn-copy { flex: 1; min-width: 0; min-height: 44px; display: flex; flex-direction: column; justify-content: center; padding: var(--ot-space-2) 0; border: 0; background: none; color: var(--ot-text); text-align: left; font-size: var(--ot-text-base); cursor: pointer; overflow-wrap: anywhere; }
.otn-long { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-frame .otn-star { flex: none; width: 44px; height: 44px; padding: 0; border: 0; background: none; color: var(--ot-muted); font-size: var(--ot-text-lg); cursor: pointer; }
.ots-frame .otn-star[aria-pressed="true"] { color: var(--ot-text); }
.otn-more { align-self: flex-start; min-height: 44px; }
.otn-link { display: inline-flex; align-items: center; min-height: 44px; }
.otn-said:empty { display: none; }
.otn-fold > summary { cursor: pointer; min-height: 44px; display: flex; align-items: center; font-weight: 600; }
`;
