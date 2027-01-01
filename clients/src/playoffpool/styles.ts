/** The playoff pool page. */
export const POOL_CSS = `
.pp-seg { flex-wrap: wrap; }
.pp-bracket { display: flex; align-items: center; min-height: 44px; }
.pp-clubs, .pp-best, .pp-list { list-style: none; margin: 0; padding: 0; }
.pp-clubs, .pp-best { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 9.4em), 1fr)); gap: var(--ot-space-2); }
.pp-clubs li, .pp-best li { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; }
.pp-club { min-width: 0; overflow-wrap: anywhere; }
.pp-clubs li[data-out] .ont-logo { opacity: 0.5; }
.pp-clubs li[data-out] strong { color: var(--ot-muted); font-weight: 400; }
.pp-seed { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.pp-under { display: block; color: var(--ot-muted); font-size: var(--ot-text-xs); overflow-wrap: anywhere; }
.pp-row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); padding: var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); }
.pp-who { flex: 1 1 8em; min-width: 0; overflow-wrap: anywhere; }
.pp-hurt { color: var(--ot-muted); font-size: var(--ot-text-xs); margin-left: var(--ot-space-2); }
.pp-points { font-variant-numeric: tabular-nums; font-weight: 700; }
.pp-take { display: flex; align-items: center; gap: 4px; min-height: 44px; font-size: var(--ot-text-xs); cursor: pointer; }
.pp-row[data-taken] :is(strong, .pp-points) { color: var(--ot-muted); text-decoration: line-through; }
`;
