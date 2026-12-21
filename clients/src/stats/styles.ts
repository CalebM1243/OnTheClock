/** The stats page's own styles, over the shared site look (site/base.ts, which the
 * dashboard's styles start with). The setup form reuses the dashboard's (`.otd-setup`). */
export const STATS_CSS = `
.ots-hero { padding: var(--ot-space-5) 0 var(--ot-space-4); border-bottom: 1px solid var(--ot-line); }
.ots-hero h2 { margin: var(--ot-space-3) 0 var(--ot-space-1); display: flex; align-items: baseline; flex-wrap: wrap; gap: var(--ot-space-2) var(--ot-space-3); font-weight: 600; }
.ots-big { font-size: 56px; font-weight: 700; color: var(--ot-text); line-height: 1; font-variant-numeric: tabular-nums; letter-spacing: -0.03em; }
.ots-big-unit { font-size: var(--ot-text-lg); color: var(--ot-text-2); font-weight: 500; }
.ots-sub { margin: 0 0 var(--ot-space-5); color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 0; border-top: 1px solid var(--ot-line); }
.ots-tile { padding: var(--ot-space-3) var(--ot-space-4) 0 0; display: flex; flex-direction: column; gap: 2px; }
.ots-tile + .ots-tile { padding-left: var(--ot-space-4); border-left: 1px solid var(--ot-line); }
.ots-tile strong { font-size: var(--ot-text-lg); font-weight: 650; font-variant-numeric: tabular-nums; letter-spacing: -0.01em; }
.ots-tile span { color: var(--ot-muted); font-size: var(--ot-text-sm); line-height: 1.35; }
.ots-card { border-color: var(--ot-line); background: transparent; border-radius: var(--ot-radius-md); padding: var(--ot-space-5) var(--ot-space-5) var(--ot-space-4); }
.ots-head { margin: 0 0 var(--ot-space-4); }
.ots-card h3.ots-head-kicker { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-xs); font-weight: 700; letter-spacing: .1em; text-transform: uppercase; color: var(--ot-accent); }
.ots-headline { margin: 0; font-size: var(--ot-text-xl); line-height: 1.25; font-weight: 650; letter-spacing: -0.01em; text-wrap: balance; max-width: 40ch; }
.ots-head-sub { margin: var(--ot-space-2) 0 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-fold { margin-top: var(--ot-space-3); }
.ots-fold > summary { color: var(--ot-muted); font-size: var(--ot-text-xs); letter-spacing: .04em; }
.ots-fold > summary:hover { color: var(--ot-text); }
.ots-tipframe { position: relative; width: 100%; touch-action: pan-y; }
.ots-tip { position: absolute; z-index: 2; pointer-events: none; display: flex; flex-direction: column; gap: 3px; min-width: 150px; max-width: 280px; padding: var(--ot-space-2) var(--ot-space-3); border-radius: var(--ot-radius-sm, 6px); background: var(--ot-raised); border: 1px solid var(--ot-line-strong); box-shadow: 0 6px 20px rgba(0,0,0,.45); font-size: var(--ot-text-xs); color: var(--ot-text-2); }
.ots-tip strong { font-size: var(--ot-text-xs); letter-spacing: .08em; text-transform: uppercase; color: var(--ot-muted); margin-bottom: 2px; }
.ots-tip-row { display: grid; grid-template-columns: 10px 1fr auto; align-items: center; gap: 7px; }
.ots-tip-row i { width: 10px; height: 3px; border-radius: 2px; }
.ots-tip-row b { color: var(--ot-text); font-variant-numeric: tabular-nums; }
.ots-band { transition: fill .1s; }
.ots-mark:hover .ots-band { fill: var(--ot-raised); }
.ots-hl-title { font-size: var(--ot-text-sm); font-weight: 600; }
.ots-sized { width: 100%; min-width: 0; }
.ots-chart { display: block; max-width: 100%; height: auto; margin: 6px 0; font-family: inherit; }
.ots-mark:hover circle, .ots-mark:hover rect[fill]:not([fill="transparent"]) { filter: brightness(1.2); }
.ots-legend { display: flex; gap: var(--ot-space-4); flex-wrap: wrap; font-size: var(--ot-text-xs); color: var(--ot-muted); margin: var(--ot-space-1) 0 var(--ot-space-2); }
.ots-legend span { display: inline-flex; align-items: center; gap: 6px; }
.ots-legend i { width: 12px; height: 4px; border-radius: 2px; display: inline-block; }
.ots-notes { margin: var(--ot-space-2) 0 var(--ot-space-3); padding-left: 18px; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-notes li { margin: 3px 0; }
.ots-frame details { margin: var(--ot-space-2) 0; }
.ots-frame table { margin-top: var(--ot-space-2); display: block; overflow-x: auto; }
.ots-frame th, .ots-frame td { white-space: nowrap; }
.ots-source { display: inline-block; padding: 3px 0; margin-top: 6px; font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
@media (pointer: coarse) { .ots-frame summary { padding: 12px 0; line-height: 1.3; } .ots-source { padding: 12px 0; } }
.ots-two { display: grid; grid-template-columns: 1fr; gap: var(--ot-space-4); }
@media (min-width: 900px) { .ots-two { grid-template-columns: 1fr 1fr; } }
.ots-highlights { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: var(--ot-space-4); }
.ots-hl-value { display: block; font-size: 28px; font-weight: 700; color: var(--ot-text); font-variant-numeric: tabular-nums; margin-bottom: var(--ot-space-1); }
.ots-status button { min-height: var(--ot-control); padding: 0 18px; border-radius: var(--ot-radius-md); border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
@media (max-width: 520px) { .ots-big { font-size: 44px; } .ots-tile + .ots-tile { padding-left: 0; border-left: 0; } .ots-tile { border-bottom: 1px solid var(--ot-line); padding-bottom: var(--ot-space-3); } .ots-headline { font-size: var(--ot-text-lg); } }
`;
