/** The milestones page's own styles, on top of the stats page's (`stats/styles.ts`). */
export const MILESTONES_CSS = `
.ots-card.oms-card, .ots-card.oms-fold { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.ots-card.oms-fold:not([open]) { gap: 0; }
.ots-page .oms-card h2 { margin: 0; font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.oms-wink, .oms-none, .oms-fold p { margin: 0; }
.oms-wink, .oms-team { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.oms-list { list-style: none; margin: 0; padding: 0; }
.oms-row { display: flex; align-items: flex-start; gap: var(--ot-space-3); padding: var(--ot-space-3) 0; border-top: 1px solid var(--ot-line); }
.oms-row:first-child { border-top: 0; }
.oms-who { display: flex; flex-direction: column; flex: 1; gap: var(--ot-space-1); min-width: 0; overflow-wrap: anywhere; }
.oms-bar { display: block; height: 6px; border-radius: var(--ot-radius-sm); background: var(--ot-raised); overflow: hidden; }
.oms-bar > span { display: block; height: 100%; background: var(--ot-accent-mark); }
.oms-bar[data-reached="true"] > span { background: var(--ot-gain); }
.oms-more { align-self: flex-start; min-height: 44px; }
@media (min-width: 900px) { .oms-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--ot-space-6); } .oms-row:nth-child(2) { border-top: 0; } }
.oms-fold > summary { cursor: pointer; min-height: 44px; display: flex; align-items: center; font-weight: 600; }
`;
