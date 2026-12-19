/** The Managers tab's own styles (after the league page's shared ones). */
export const PROFILES_CSS = `
.otl-profiles { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-3); grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); }
.otl-profile h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-md); }
.otl-badges { display: flex; flex-wrap: wrap; gap: 6px; margin: 0 0 var(--ot-space-3); min-height: 0; }
.otl-badges:empty { display: none; }
.otl-badge { padding: 2px 10px; border-radius: var(--ot-radius-pill); background: var(--ot-accent-bg); border: 1px solid var(--ot-accent-line); color: var(--ot-accent-text); font-size: var(--ot-text-xs); font-weight: 650; }
.otl-stats { display: grid; grid-template-columns: auto 1fr; gap: 6px var(--ot-space-4); margin: 0; font-size: var(--ot-text-sm); }
.otl-stats dt { color: var(--ot-muted); }
.otl-stats dd { margin: 0; color: var(--ot-text); }
`;
