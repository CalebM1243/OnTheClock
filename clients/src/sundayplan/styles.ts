/** "Your Sunday", over the shared site look. */
export const SUNDAY_CSS = `
.osp-back { margin: 0 0 var(--ot-space-3); }
.osp-note { margin: 0 0 var(--ot-space-3); color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.osp-todo { margin-bottom: var(--ot-space-4); } .osp-todo h2, .osp-slot h2 { margin: 0 0 var(--ot-space-2); font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.osp-todo ul { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-2); }
.osp-todo li, .osp-lost { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-2); }
.osp-lost { margin-bottom: var(--ot-space-2); }
.osp-slot { margin-top: var(--ot-space-4); }
.osp-slot > ul { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-3); }
@media (min-width: 900px) { .osp-slot > ul { grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; } }
.osp-game h3 { margin: 0; font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.osp-game p { margin: var(--ot-space-1) 0 0; }
.osp-top { color: var(--ot-accent); font-weight: 700; }
.osp-state, .osp-weight { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.osp-game h4 { margin: var(--ot-space-3) 0 var(--ot-space-1); font-size: var(--ot-text-base); }
.osp-men { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-2); }
.osp-men li { display: flex; align-items: center; gap: var(--ot-space-2); min-height: 44px; }
.osp-who { flex: 1; min-width: 0; } .osp-who small { display: block; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.osp-points { font-variant-numeric: tabular-nums; white-space: nowrap; }
`;
