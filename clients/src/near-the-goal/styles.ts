export const NEAR_GOAL_CSS = `
.otng { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); }
.otng-note { margin: 0; color: var(--ot-text-2); }
.otng-card { min-width: 0; }
/* With large text the table is wider than the card and scrolls inside it. */
.otng-scroll { overflow-x: auto; }
.otng-card .otng-table { display: table; width: 100%; border-collapse: collapse; }
.otng-card .otng-table th, .otng-card .otng-table td { padding: var(--ot-space-2) 2px; border-top: 1px solid var(--ot-line); text-align: right; vertical-align: middle; white-space: normal; }
.otng-card .otng-table th:first-child { text-align: left; width: 42%; }
.otng-card .otng-table abbr { text-decoration: none; }
.otng-card .otng-table thead th { border-top: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; letter-spacing: 0; text-transform: none; }
.otng-who { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; }
.otng-name { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otng-card .otng-name { min-width: 4.5em; }
.otng-bar { display: block; height: 4px; margin-top: 2px; background: var(--ot-line); border-radius: var(--ot-radius-sm); }
.otng-bar i { display: block; height: 100%; background: var(--ot-accent); border-radius: var(--ot-radius-sm); }
@media (forced-colors: active) { .otng-bar { height: 6px; border: 1px solid CanvasText; } .otng-bar i { forced-color-adjust: none; background: CanvasText; } }
@media (max-width: 480px) { .otng-card .otng-table .otng-pic { display: none; } .otng-card { padding-left: var(--ot-space-2); padding-right: var(--ot-space-2); } }
`;
