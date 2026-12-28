/** The injury report's own styles, over the frame and cards. */
export const INJURIES_CSS = `
.oti h2 { margin: 0 0 var(--ot-space-3); font: 700 var(--ot-text-title)/1.1 var(--ot-font-head); }
.oti-filters { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); margin-bottom: var(--ot-space-4); align-items: center; }
.oti-positions button { min-width: 0; }
.oti-missed { display: flex; gap: var(--ot-space-2); align-items: center; min-height: 44px; }
.oti-games { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-3); grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr)); }
.oti-games > li > * { margin: 0 0 var(--ot-space-1); }
.oti h3 { font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.oti-who { display: flex; align-items: center; gap: var(--ot-space-3); }
.oti-name { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.oti-meta { display: flex; align-items: center; gap: var(--ot-space-2); }
.oti-when, .oti-across { display: inline-flex; align-items: center; min-height: var(--ot-control); }
.oti-when, .oti-note { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.oti-men, .oti-days { list-style: none; margin: 0; padding: 0; }
.oti-man { padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); }
.oti-man p { margin: 0 0 var(--ot-space-1); }
.oti-days { display: flex; flex-wrap: wrap; gap: var(--ot-space-1) var(--ot-space-3); margin-bottom: var(--ot-space-1); }
.oti-day { font-weight: 700; }
.oti-note { margin: var(--ot-space-3) 0 0; }
`;
