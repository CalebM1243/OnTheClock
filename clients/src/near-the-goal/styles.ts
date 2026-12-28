export const NEAR_GOAL_CSS = `
.otng { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); }
.otng-note { margin: 0; color: var(--ot-text-2); }
.otng-card { min-width: 0; }
.otng-card .otng-table { display: table; width: 100%; border-collapse: collapse; table-layout: fixed; }
.otng-card .otng-table th, .otng-card .otng-table td { padding: var(--ot-space-2) 2px; border-top: 1px solid var(--ot-line); text-align: right; vertical-align: middle; white-space: normal; }
.otng-card .otng-table th:first-child { text-align: left; width: 42%; }
.otng-card .otng-table abbr { text-decoration: none; }
.otng-card .otng-table thead th { border-top: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; letter-spacing: 0; text-transform: none; }
.otng-who { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; }
.otng-name { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otng-club { color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 400; }
.otng-bar { display: block; height: 4px; margin-top: 2px; background: var(--ot-line); border-radius: var(--ot-radius-sm); }
.otng-bar i { display: block; height: 100%; background: var(--ot-accent); border-radius: var(--ot-radius-sm); }
@media (max-width: 480px) { .otng-card .otng-table .otng-pic { display: none; } .otng-card { padding-left: var(--ot-space-2); padding-right: var(--ot-space-2); } }
`;
