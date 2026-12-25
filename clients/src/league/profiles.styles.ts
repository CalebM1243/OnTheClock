/** The Managers tab's own styles (after the league page's shared ones). */
export const PROFILES_CSS = `
.otl-profiles { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-3); grid-template-columns: repeat(auto-fill, minmax(min(100%, 340px), 1fr)); }
.otl-profile { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-profile-head { display: flex; align-items: center; gap: var(--ot-space-3); }
.ots-card .otl-profile-head h2 { margin: 0; line-height: 1.15; overflow-wrap: anywhere; }
.otl-badges { list-style: none; margin: 2px 0 0; padding: 0; display: flex; flex-direction: column; gap: 6px; font-size: var(--ot-text-sm); line-height: 1.5; color: var(--ot-muted); }
.otl-badge { padding: 2px var(--ot-space-2); border-radius: var(--ot-radius-sm); background: var(--ot-raised); color: var(--ot-text-2); font-size: var(--ot-text-xs); font-weight: 650; }
.otl-stats { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--ot-space-3); margin: 0; }
.otl-stats dt { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 600; }
.otl-stats dd { margin: 2px 0 0; display: flex; flex-direction: column; gap: 2px; }
.otl-stat-small { color: var(--ot-text-2); font-size: var(--ot-text-xs); line-height: 1.35; overflow-wrap: anywhere; }
.otl-stat-small[data-tone="up"] { color: var(--ot-good); }
.otl-stat-small[data-tone="down"] { color: var(--ot-bad); }
.ots-card .otl-regret { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 2px var(--ot-space-3); margin: 0; padding-top: var(--ot-space-3); border-top: 1px solid var(--ot-line); font-size: var(--ot-text-sm); color: var(--ot-text-2); overflow-wrap: anywhere; }
`;
