/** The trending page: the choices, then one row a player with a bar for how many. */
export const TRENDING_CSS = `
.ott-card { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.ott-choices { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-3); }
.ott-pick { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.ott-pick select { min-width: 0; min-height: 44px; max-width: 100%; }
.ott-list { list-style: none; margin: 0; padding: 0; }
.ott-row { display: flex; align-items: center; gap: var(--ot-space-3); padding: var(--ot-space-3) 0; border-top: 1px solid var(--ot-line); }
.ott-words { flex: 1; min-width: 0; display: flex; flex-direction: column; overflow-wrap: anywhere; }
.ott-name .op-injury { vertical-align: middle; }
.ott-facts, .ott-fact, .ott-credit, .ott-none { margin: 0; font-size: var(--ot-text-sm); color: var(--ot-muted); }
.ott-fact { color: var(--ot-text-2); }
.ott-free { font-size: var(--ot-text-sm); font-weight: 600; color: var(--ot-text); }
.ott-count { flex: none; width: 76px; display: flex; flex-direction: column; align-items: flex-end; gap: var(--ot-space-1); font-variant-numeric: tabular-nums; }
.ott-bar { display: block; width: 100%; height: 6px; border-radius: var(--ot-radius-sm); background: var(--ot-inset); }
.ott-bar span { display: block; height: 100%; margin-left: auto; border-radius: var(--ot-radius-sm); background: var(--ot-text-2); }
@media (max-width: 359px) { .ott-row { gap: var(--ot-space-2); } .ott-count { width: 56px; } }
@media (forced-colors: active) { .ott-bar span { background: CanvasText; forced-color-adjust: none; } }
`;
