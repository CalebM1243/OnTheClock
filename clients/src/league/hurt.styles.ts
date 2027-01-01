export const HURT_CSS = `
.otl-hurt .ot-seg { display: flex; align-self: stretch; }
.otl-hurt .ot-seg button { flex: 1 1 0; min-width: 0; padding: 0 var(--ot-space-1); }
.otl-hurt h2 { margin: var(--ot-space-4) 0 var(--ot-space-2); font-size: var(--ot-text-md); }
.otl-hurt ul { list-style: none; margin: 0; padding: 0; }
.otl-hurt li { position: relative; display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 0 var(--ot-space-2); align-items: center; padding: var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); }
.otl-hurt li small { display: block; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otl-hurt li .otl-tag { margin-left: var(--ot-space-1); }
.otl-hurt .otl-note a { display: flex; align-items: center; min-height: 44px; }
/* On a laptop the switch is the size of its words. */
@media (min-width: 900px) { .otl-hurt .ot-seg { display: inline-flex; align-self: flex-start; } .otl-hurt .ot-seg button { flex: 0 0 auto; min-width: 72px; min-height: 44px; padding: 0 var(--ot-space-4); } }
`;
