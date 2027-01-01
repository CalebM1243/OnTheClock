import { NARROW_CSS } from "../site/narrow.styles";

export const CORRECTIONS_CSS = `${NARROW_CSS}
.osc-card h2 { margin: 0 0 var(--ot-space-2); }
.osc-players, .osc-mine { list-style: none; margin: 0; padding: 0; }
.osc-players li { display: flex; gap: var(--ot-space-3); align-items: center;
  padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); }
.osc-who { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.osc-who small, .osc-stat, .osc-note { color: var(--ot-muted); }
.osc-mine p { margin: 0 0 var(--ot-space-3); }
.osc-week { display: flex; gap: var(--ot-space-3); align-items: center; justify-content: space-between; }
.osc-week strong { font-size: var(--ot-text-md); }
.osc-week .ot-btn { flex: none; min-width: var(--ot-control); }
`;
