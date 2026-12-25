/** The What's new page's own styles, over the shared site look and the stats page's. */
export const NEW_CSS = `
.ots-frame > :not(.ots-header, .ot-sitefoot) { max-width: 760px; }
.otn-list { list-style: none; margin: 0; padding: 0; }
.otn-list li { border-top: 1px solid var(--ot-line); }
.otn-list li:first-child { border-top: 0; }
.otn-row { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 56px; padding: var(--ot-space-2) 0; box-sizing: border-box; color: var(--ot-text); text-decoration: none; }
.otn-row:hover .otn-title { text-decoration: underline; }
.otn-words { display: flex; flex: 1; flex-direction: column; gap: 2px; min-width: 0; }
.otn-title { display: flex; align-items: center; gap: 6px; font-weight: 500; }
.otn-text { color: var(--ot-text-2); }
.otn-row svg { flex: none; color: var(--ot-muted); }
`;
