/** The stats page's own styles, over the shared site look (site/base.ts, which the
 * dashboard's styles start with). The setup form reuses the dashboard's (`.otd-setup`). */
export const STATS_CSS = `
.ots-hero { padding: var(--ot-space-6); border-radius: var(--ot-radius-lg); background: linear-gradient(135deg, var(--ot-accent-bg) 0%, var(--ot-surface) 60%); border: 1px solid var(--ot-accent-line); }
.ots-hero h2 { margin: var(--ot-space-2) 0 var(--ot-space-1); font-size: var(--ot-text-xl); font-weight: 600; }
.ots-big { font-size: 64px; font-weight: 800; color: var(--ot-accent); line-height: 1; font-variant-numeric: tabular-nums; margin-right: 6px; letter-spacing: -0.02em; }
.ots-sub { margin: 0 0 var(--ot-space-5); color: var(--ot-muted); }
.ots-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: var(--ot-space-3); }
.ots-tile { background: var(--ot-surface); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); padding: var(--ot-space-3) var(--ot-space-4); display: flex; flex-direction: column; gap: 2px; }
.ots-tile strong { font-size: var(--ot-text-xl); font-variant-numeric: tabular-nums; }
.ots-tile span { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-sized { width: 100%; min-width: 0; }
.ots-chart { display: block; max-width: 100%; height: auto; margin: 6px 0; font-family: inherit; }
.ots-mark:hover circle, .ots-mark:hover rect[fill]:not([fill="transparent"]) { filter: brightness(1.2); }
.ots-legend { display: flex; gap: var(--ot-space-4); flex-wrap: wrap; font-size: var(--ot-text-sm); color: var(--ot-text-2); margin: var(--ot-space-1) 0; }
.ots-legend span { display: inline-flex; align-items: center; gap: 6px; }
.ots-legend i { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }
.ots-notes { margin: var(--ot-space-3) 0; padding-left: 18px; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-notes li { margin: 3px 0; }
.ots-frame details { margin: var(--ot-space-2) 0; }
.ots-frame table { margin-top: var(--ot-space-2); display: block; overflow-x: auto; }
.ots-frame th, .ots-frame td { white-space: nowrap; }
.ots-source { display: inline-block; padding: 3px 0; margin-top: 6px; font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
@media (pointer: coarse) { .ots-frame summary { padding: 12px 0; line-height: 1.3; } .ots-source { padding: 12px 0; } }
.ots-two { display: grid; grid-template-columns: 1fr; gap: var(--ot-space-4); }
@media (min-width: 900px) { .ots-two { grid-template-columns: 1fr 1fr; } }
.ots-highlights { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: var(--ot-space-4); }
.ots-hl-value { display: block; font-size: 36px; font-weight: 800; color: var(--ot-accent); font-variant-numeric: tabular-nums; margin-bottom: var(--ot-space-1); }
.ots-status button { min-height: var(--ot-control); padding: 0 18px; border-radius: var(--ot-radius-md); border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
@media (max-width: 520px) { .ots-big { font-size: 48px; } .ots-hero { padding: var(--ot-space-5) var(--ot-space-4); } }
`;
