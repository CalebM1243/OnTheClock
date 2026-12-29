import { NARROW_CSS } from "../site/narrow.styles";

export const ROLES_CSS = `${NARROW_CSS}
.otro { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); }
.otro-said { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.otro-note { margin: 0; color: var(--ot-text-2); }
.otro-card { min-width: 0; }
.otro-list { list-style: none; margin: 0; padding: 0; }
.otro-row { display: flex; align-items: flex-start; gap: var(--ot-space-3); padding: var(--ot-space-3) 0; border-top: 1px solid var(--ot-line); }
.otro-row:first-child { border-top: 0; }
.otro-who { display: flex; flex-direction: column; min-width: 0; gap: 2px; overflow-wrap: anywhere; }
.otro-club, .otro-when { color: var(--ot-muted); font-size: var(--ot-text-sm); }
`;
