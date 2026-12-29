export const OFFENSES_CSS = `
.otof { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); }
.otof-note { margin: 0; color: var(--ot-text-2); }
.otof-card { min-width: 0; }
.otof-figure { margin: 0 auto; max-width: 520px; }
.otof-chart { display: block; width: 100%; height: auto; }
.otof-axis { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otof-right { text-align: right; }
.otof-spot { cursor: pointer; }
.otof-spot circle { fill: var(--ot-surface); stroke: var(--ot-line); }
.otof-spot text { fill: var(--ot-text-2); font-size: var(--ot-text-xs); text-anchor: middle; }
.otof-chosen circle { stroke: var(--ot-accent); stroke-width: 3; }
.otof-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 200px), 1fr)); gap: var(--ot-space-3); margin: 0; }
.otof-list dt { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otof-list dd { margin: 0; font-weight: 600; }
.otof-was { display: block; margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 400; }
.otof-card .otof-table th, .otof-card .otof-table td { text-align: right; vertical-align: top; }
.otof-card .otof-table th:first-child { position: sticky; left: 0; background: var(--ot-surface); text-align: left; }
.otof-table button { min-height: 44px; min-width: 44px; padding: 0; border: 0; background: none; color: inherit; font: inherit; text-decoration: underline; cursor: pointer; }
`;
