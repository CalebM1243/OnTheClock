/** The scoring page's own styles. */
export const SCORING_CSS = `
.ots-card.osg-card { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ots-page .osg-card h2 { margin: 0; font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.osg-card p { margin: 0; }
.osg-card ol, .osg-card ul { list-style: none; margin: 0; padding: 0; }
.osg-card ol li { display: flex; align-items: center; gap: var(--ot-space-3); padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); }
.osg-who { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.osg-note { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.osg-positions li { display: flex; justify-content: space-between; gap: var(--ot-space-3); padding: var(--ot-space-1) 0; }
@media (min-width: 900px) { .osg-card ol { columns: 2; column-gap: var(--ot-space-5, 32px); } .osg-card ol li { break-inside: avoid; } }
`;
