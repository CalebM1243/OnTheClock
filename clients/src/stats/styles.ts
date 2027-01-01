/** The stats page's own styles, over the shared site look (site/base.ts, which the
 * dashboard's styles start with). The setup form reuses the dashboard's (`.otd-setup`). */
export const STATS_CSS = `
.ots-hero { display: flex; flex-direction: column; gap: var(--ot-space-5); padding: var(--ot-space-5); border-radius: var(--ot-radius-lg); background: linear-gradient(150deg, color-mix(in srgb, var(--ot-accent) 20%, var(--ot-surface)), var(--ot-surface) 58%); box-shadow: var(--ot-lead-shadow); }
.ots-hero-main { display: grid; gap: var(--ot-space-5); }
.ots-hero h2 { margin: var(--ot-space-3) 0 var(--ot-space-4); display: flex; flex-direction: column; gap: var(--ot-space-3); font-weight: 600; }
.ots-figure { display: flex; align-items: baseline; flex-wrap: wrap; gap: var(--ot-space-1) var(--ot-space-3); }
.ots-big { font: 700 var(--ot-text-hero)/.9 var(--ot-font-head); color: var(--ot-text); font-variant-numeric: tabular-nums; }
.ots-big-unit { font-family: var(--ot-font); font-size: var(--ot-text-base); color: var(--ot-text-2); font-weight: 500; }
.ots-range { position: relative; display: block; width: 100%; max-width: 320px; height: 6px; margin: var(--ot-space-1) 0; border-radius: var(--ot-radius-pill); background: var(--ot-raised); }
.ots-range::before { content: ""; position: absolute; top: 0; bottom: 0; left: var(--a); width: calc(var(--b) - var(--a)); border-radius: var(--ot-radius-pill); background: var(--ot-series-1); }
.ots-range::after { content: ""; position: absolute; top: -3px; left: calc(var(--p) - 6px); width: 12px; height: 12px; border-radius: 50%; background: var(--ot-text); }
.ots-sub { margin: 0 0 var(--ot-space-2); color: var(--ot-text-2); font-size: var(--ot-text-base); max-width: 62ch; text-wrap: pretty; }
.ots-sub a { display: inline-block; padding: 13px 0; margin: -13px 0; }
.ots-share { display: flex; align-items: center; gap: var(--ot-space-4); }
.ots-share .ots-tile { padding: 0; background: none; box-shadow: none; } .ots-share .ots-tile strong { font-size: var(--ot-text-xl); }
.ots-seats { flex: none; display: grid; grid-template-columns: repeat(10, 9px); gap: 4px; } .ots-seats i { height: 9px; border-radius: 2px; background: var(--ot-line-strong); } .ots-seats .ots-seat-on { background: var(--ot-series-1); }
.ots-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); grid-auto-rows: 1fr; gap: var(--ot-space-3); }
.ots-tile { display: flex; flex-direction: column; gap: 6px; padding: var(--ot-space-3) var(--ot-space-4); border-radius: var(--ot-radius-md); background: var(--ot-inset); box-shadow: 0 0 0 1px var(--ot-tile-edge); }
.ots-tile strong { font: 700 var(--ot-text-xl)/1 var(--ot-font-head); font-variant-numeric: tabular-nums; }
.ots-tile span { color: var(--ot-text-2); font-size: var(--ot-text-sm); line-height: 1.35; }
.ots-pair { display: grid; gap: 3px; } .ots-pair i { height: 6px; border-radius: 2px; background: var(--ot-series-1); } .ots-pair i + i { background: var(--ot-text-2); }
@media (min-width: 900px) { .ots-hero { padding: var(--ot-space-6); } .ots-hero-main { grid-template-columns: minmax(0, 1fr) auto; align-items: center; } }
.ots-head { margin: 0 0 var(--ot-space-4); }
.ots-frame .ots-two { align-items: start; }
.ots-card h3.ots-headline { margin: 0; font: 700 var(--ot-text-xl)/1.15 var(--ot-font-head); text-wrap: balance; max-width: 40ch; }
.ots-head-sub { text-wrap: pretty; margin: var(--ot-space-2) 0 0; color: var(--ot-muted); font-size: var(--ot-text-base); }
.ots-speed-fold > summary { font-weight: 600; } .ots-speed-fold .ots-highlight { margin-top: var(--ot-space-4); padding: 0; border: 0; background: none; box-shadow: none; }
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
.ots-legend i[data-hollow] { width: 9px; height: 9px; box-sizing: border-box; border: 2px solid currentColor; border-radius: 50%; background: var(--ot-surface); }
/* Contrast themes: chart words and lines take the system's text color (SVG keeps its own
   otherwise), and the legend keeps its squares, which say which bar is ours. */
@media (forced-colors: active) { .ots-chart text { fill: CanvasText; } .ots-chart line { stroke: CanvasText; } .ots-legend i, .ots-tip-row i { forced-color-adjust: none; } }
.ots-notes { margin: var(--ot-space-2) 0 var(--ot-space-3); padding-left: 18px; color: var(--ot-muted); font-size: var(--ot-text-base); }
.ots-notes li { margin: 3px 0; }
.ots-card details { margin-top: var(--ot-space-2); }
.ots-frame table { margin-top: var(--ot-space-2); display: block; overflow-x: auto; }
.ots-frame th, .ots-frame td { white-space: nowrap; }
.ots-frame .ots-box { overflow-x: auto; }
.ots-frame .ots-box table { display: table; }
.ots-source { display: inline-block; padding: 3px 0; margin-top: 6px; font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
/* In a sentence it keeps the lines evenly apart. */
p > .ots-source { display: inline; margin-top: 0; padding: 5px 0; }
@media (pointer: coarse) { .ots-source, p > .ots-source { padding: 15px 0; } }
.ots-two { display: grid; grid-template-columns: 1fr; gap: var(--ot-space-4); align-items: start; }
@media (min-width: 900px) { .ots-two { grid-template-columns: 1fr 1fr; } }
.ots-highlights { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: var(--ot-space-4); }
.ots-hl-value { display: block; margin-bottom: var(--ot-space-2); font: 700 var(--ot-text-title)/1 var(--ot-font-head); color: var(--ot-text); font-variant-numeric: tabular-nums; }
.ots-status button { min-height: var(--ot-control); padding: 0 18px; border-radius: var(--ot-radius-md); border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
.ots-two > .ots-card { min-width: 0; }
@media (max-width: 520px) { .ots-card h3.ots-headline { font-size: var(--ot-text-lg); } }
@media (forced-colors: active) { .ots-range { border: 1px solid CanvasText; } .ots-range::before, .ots-range::after { forced-color-adjust: none; } }
@media (forced-colors: active) { .ots-seats i { border: 1px solid GrayText; } .ots-seats .ots-seat-on, .ots-pair i { forced-color-adjust: none; background: CanvasText; } .ots-pair i + i { background: GrayText; } }
`;
