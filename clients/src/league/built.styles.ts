/** "How teams were built": the bars and their key. Every bar has its words beside it. */
export const BUILT_CSS = `
.otlb-bar { display: flex; height: 12px; border-radius: var(--ot-radius-sm); overflow: hidden; background: var(--ot-inset); }
.otlb-big .otlb-bar { height: 28px; }
.otlb-bar i { display: block; height: 100%; }
.otlb-bar i + i { border-left: 2px solid var(--ot-surface); }
.otlb-bar [data-source="drafted"], .otlb-dot[data-source="drafted"] { background: var(--ot-accent-mark); }
.otlb-bar [data-source="kept"], .otlb-dot[data-source="kept"] { background: var(--ot-accent-text); }
.otlb-bar [data-source="added"], .otlb-dot[data-source="added"] { background: var(--ot-text); }
.otlb-bar [data-source="traded"], .otlb-dot[data-source="traded"] { background: var(--ot-muted); }
.otlb-bar [data-source="before"], .otlb-dot[data-source="before"] { background: var(--ot-line-strong); }
.otlb-bar [data-source="other"], .otlb-dot[data-source="other"] { background: var(--ot-line); }
.otlb-key { margin: var(--ot-space-2) 0 0; padding: 0; list-style: none; display: flex; flex-wrap: wrap; gap: var(--ot-space-2) var(--ot-space-4); font-size: var(--ot-text-sm); }
.otlb-key li { display: flex; align-items: center; gap: var(--ot-space-1); }
.otlb-dot { width: 10px; height: 10px; border-radius: 50%; flex: none; }
.otlb-finding { font-weight: 700; overflow-wrap: anywhere; }
.otlb-controls { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); }
.otlb-controls label { display: flex; align-items: center; gap: var(--ot-space-2); min-height: 44px; }
.otlb-controls select { min-height: 44px; }
.otlb-teams, .otlb-weeks, .otlb-players { margin: var(--ot-space-3) 0 0; padding: 0; list-style: none; }
.otlb-teams li, .otlb-weeks li { margin: 0 0 var(--ot-space-3); }
.otlb-name { margin: 0 0 var(--ot-space-1); font-weight: 600; overflow-wrap: anywhere; }
.otlb-teams [data-mine] .otlb-name { color: var(--ot-accent-text); }
.otlb-mix { margin: var(--ot-space-1) 0 0; font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.otlb-players li { display: flex; justify-content: space-between; gap: var(--ot-space-3); padding: var(--ot-space-1) 0; }
.otlb-players li span { min-width: 0; overflow-wrap: anywhere; }
.otlb-players li b { flex: none; font-variant-numeric: tabular-nums; }
@media (min-width: 900px) { .otl-page.otlb[data-cols] > .otlb-wide { grid-column: 1 / -1; } }
`;
