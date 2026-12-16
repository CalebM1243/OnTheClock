/** The Managers tab's own styles (after the league page's shared ones). */
export const PROFILES_CSS = `
.otl-profiles { list-style: none; margin: 0; padding: 0; display: grid; gap: 14px; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); }
.otl-profile h2 { margin: 0 0 8px; font-size: 18px; }
.otl-badges { display: flex; flex-wrap: wrap; gap: 6px; margin: 0 0 10px; min-height: 0; }
.otl-badges:empty { display: none; }
.otl-badge { padding: 4px 10px; border-radius: 999px; background: #2a2110; border: 1px solid #5c4512; color: #ffd27a; font-size: 13px; font-weight: 600; }
.otl-stats { display: grid; grid-template-columns: auto 1fr; gap: 6px 14px; margin: 0; font-size: 14px; }
.otl-stats dt { color: #a7b1bf; }
.otl-stats dd { margin: 0; color: #eef1f5; }
`;
