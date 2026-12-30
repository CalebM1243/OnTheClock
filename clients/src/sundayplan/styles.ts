import { GOAL_CSS } from "../league/goal-line.styles";

/** "Your Sunday", over the shared site look. */
export const SUNDAY_CSS = `${GOAL_CSS}
.osp-back { margin: 0 0 var(--ot-space-3); }
.osp-note { margin: 0 0 var(--ot-space-3); color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.osp-todo { margin-bottom: var(--ot-space-4); } .osp-todo h2, .osp-slot h2 { margin: 0 0 var(--ot-space-2); font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.osp-todo ul { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-2); }
.osp-todo li, .osp-lost { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-2); }
.osp-lost { margin-bottom: var(--ot-space-2); }
.osp-slot { margin-top: var(--ot-space-4); }
.osp-done { margin-top: var(--ot-space-4); }
.osp-done > summary { display: flex; align-items: center; min-height: 44px; font-weight: 700; cursor: pointer; }
.osp-ended { list-style: none; margin: var(--ot-space-3) 0 0; }
.osp-ended a { display: flex; align-items: center; min-height: 44px; }
.osp-slot h2 { position: sticky; top: 0; z-index: 3; margin: 0; padding: var(--ot-space-2) 0; background: var(--ot-bg); }
.osp-live { margin-left: var(--ot-space-2); padding: 2px var(--ot-space-2); border-radius: var(--ot-radius-sm); background: var(--ot-bad-bg); color: var(--ot-bad); font: 700 var(--ot-text-sm)/1.4 var(--ot-font); }
.osp-slot > ul { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-3); }
@media (min-width: 900px) { .osp-slot > ul { grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; } .osp-big { grid-column: 1 / -1; } }
.osp-game { container-type: inline-size; }
.osp-game :is(a, button) { scroll-margin-top: 64px; }
.osp-game p { margin: 0; }
.osp-top { color: var(--ot-accent-text); font-weight: 700; }
.osp-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-1) var(--ot-space-3); }
.osp-game h3 { display: flex; align-items: center; gap: var(--ot-space-3); margin: 0; font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.osp-big h3 { font-size: var(--ot-text-xl); }
.osp-game h3 .ot-club { gap: var(--ot-space-2); color: inherit; text-decoration: none; }
.osp-mid { font-variant-numeric: tabular-nums; }
.osp-state { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.osp-stake { display: flex; align-items: center; gap: var(--ot-space-2); margin-top: var(--ot-space-2); color: var(--ot-text-2); font-size: var(--ot-text-xs); }
.osp-bar { flex: 1; max-width: 220px; height: 6px; border-radius: var(--ot-radius-sm); background: var(--ot-line); overflow: hidden; }
.osp-bar > span { display: block; height: 100%; background: var(--ot-accent-mark); }
.osp-sides { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; gap: 0 var(--ot-space-3); }
.osp-side h4 { margin: var(--ot-space-3) 0 var(--ot-space-2); font-size: var(--ot-text-base); }
.osp-for h4 { color: var(--ot-link); }
.osp-against h4 { color: var(--ot-accent-text); text-align: right; }
.osp-both { grid-column: 1 / -1; }
.osp-men { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-3); }
.osp-men li { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 44px; }
.osp-against .osp-men li { flex-direction: row-reverse; text-align: right; }
.osp-who { flex: 1; min-width: 0; overflow-wrap: anywhere; } .osp-who small { display: block; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.osp-points { font-variant-numeric: tabular-nums; }
.osp-long { display: none; }
@container (min-width: 480px) { .osp-long { display: inline; } .osp-short { display: none; } }
@media (forced-colors: active) { .osp-bar { border: 1px solid CanvasText; } .osp-bar > span { background: CanvasText; } }
`;
