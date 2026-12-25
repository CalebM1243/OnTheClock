/** The scouting page's styles, over the league page's frame, form and tables. */
export const SCOUTING_CSS = `
.osc-form { grid-template-columns: 1fr auto; }
@media (max-width: 640px) { .osc-form { grid-template-columns: 1fr; } }
.osc-notes { margin: var(--ot-space-2) 0 0; padding-left: 20px; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.osc-notes li + li { margin-top: 4px; }
.ots-card h2.osc-kicker { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-xs); font-weight: 700; letter-spacing: .1em; text-transform: uppercase; color: var(--ot-accent-text); }
.osc-headline { margin: 0; font-size: var(--ot-text-xl); line-height: 1.25; font-weight: 650; letter-spacing: -0.01em; }
.osc-fold { margin-top: var(--ot-space-2); }
.osc-fold > summary, .osc-nopattern > summary { color: var(--ot-muted); font-size: var(--ot-text-xs); cursor: pointer; }
.osc-grid { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-4); grid-template-columns: repeat(auto-fill, minmax(310px, 1fr)); }
@media (max-width: 640px) { .osc-grid { grid-template-columns: 1fr; } }
.osc-grid > li { display: flex; min-width: 0; }
.osc-mate { display: flex; flex-direction: column; gap: var(--ot-space-3); width: 100%; border-color: transparent; border-radius: var(--ot-radius-lg); padding: var(--ot-space-4); }
.osc-mate-head { display: flex; align-items: center; gap: 10px; }
.ots-card .osc-mate-head h2 { margin: 0; font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); letter-spacing: 0; overflow-wrap: anywhere; }
.osc-slot { flex: none; padding: 5px 8px; border-radius: var(--ot-radius-md); background: var(--ot-inset); color: var(--ot-text-2); font: 700 var(--ot-text-base)/1 var(--ot-font-head); font-variant-numeric: tabular-nums; }
.ots-card .osc-confidence { margin: 0; display: flex; align-items: center; gap: var(--ot-space-2); font-size: var(--ot-text-xs); font-weight: 600; color: var(--ot-muted); }
.osc-dots { display: inline-flex; gap: 3px; }
.osc-dots i { width: 14px; height: 4px; border-radius: 2px; background: var(--ot-line-strong); }
.osc-dots-1 i:nth-child(-n+1), .osc-dots-2 i:nth-child(-n+2), .osc-dots-3 i { background: var(--ot-accent-mark); }
.osc-habits { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; font-size: var(--ot-text-sm); color: var(--ot-text); }
.osc-habits li { padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); line-height: 1.4; }
.ots-card .osc-quiet { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.osc-nopattern > summary { display: flex; align-items: center; gap: 4px; line-height: 1.4; }
.osc-tag { display: inline-block; padding: 0 7px; margin-right: 4px; border-radius: var(--ot-radius-pill); border: 1px solid var(--ot-line-strong); color: var(--ot-text-2); font-size: var(--ot-text-xs); font-weight: 600; }
.osc-early { font-size: var(--ot-text-sm); }
.osc-early caption { text-align: left; color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 700; letter-spacing: .1em; text-transform: uppercase; padding-bottom: var(--ot-space-1); }
.osc-early thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
.osc-early th[scope="row"] { white-space: nowrap; color: var(--ot-accent-text); font-variant-numeric: tabular-nums; vertical-align: top; width: 44px; padding-top: 13px; }
.osc-early td { padding: 10px 0; }
.osc-likely { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 9px; }
.osc-lp { display: grid; grid-template-columns: auto minmax(0, 1fr) 40px; align-items: center; gap: 3px var(--ot-space-2); } .osc-lp .op-pic, .osc-likely b { grid-row: 1 / span 2; } .osc-likely b { grid-column: 3; }
.osc-lp-name { overflow-wrap: anywhere; line-height: 1.3; }
.osc-lp-name small { display: inline-block; margin-left: 2px; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.osc-lp-bar { grid-area: 2 / 2; height: 3px; border-radius: 2px; background: var(--ot-line); overflow: hidden; }
.osc-lp-bar i { display: block; height: 100%; background: var(--ot-accent-mark); }
.osc-likely b { text-align: right; font-variant-numeric: tabular-nums; font-weight: 650; }
.osc-likely .osc-lp:first-child .osc-lp-name { font-weight: 650; } .osc-likely .osc-lp:not(:first-child) { color: var(--ot-text-2); }
.osc-grid[data-no-past] .osc-confidence { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); } .osc-grid[data-no-past] .osc-mate { position: relative; }
.osc-first h2 { margin: 0 0 var(--ot-space-3); font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.osc-first ol { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-2); }
@media (min-width: 900px) { .osc-first ol { grid-template-columns: repeat(var(--across, 5), minmax(0, 1fr)); } }
.osc-first li { display: grid; align-content: start; grid-template-columns: auto minmax(0, 1fr); gap: 10px; align-items: center; padding: 10px 12px 12px; border-radius: var(--ot-radius-lg); background: linear-gradient(160deg, color-mix(in srgb, var(--team) 46%, var(--ot-surface)), color-mix(in srgb, var(--team) 10%, var(--ot-surface)) 85%); box-shadow: var(--ot-card-shadow); }
.osc-first-pick { grid-column: 1 / -1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: var(--ot-text-xs); color: var(--ot-text-2); } .osc-first-pick b { margin-right: 4px; font: 700 var(--ot-text-md)/1 var(--ot-font-head); color: var(--ot-text); }
.osc-first-name { font: 700 var(--ot-text-lg)/1.05 var(--ot-font-head); overflow-wrap: anywhere; }
.osc-first-name small { display: block; margin-top: 4px; font: 500 var(--ot-text-sm)/1 var(--ot-font); color: var(--ot-text-2); font-variant-numeric: tabular-nums; }
.osc-wait { margin-top: var(--ot-space-3); } @media (min-width: 900px) { .osc-wait { grid-template-columns: repeat(3, 1fr); } } .osc-wait i { height: 150px; border-radius: var(--ot-radius-lg); }
@media (max-width: 360px) { .osc-first .op-pic { --d: 28px; } .osc-first-name { font-size: var(--ot-text-base); } }
@media (forced-colors: active) { .osc-lp-bar, .osc-dots i { border: 1px solid; } .osc-lp-bar i, .osc-dots-1 i:nth-child(-n+1), .osc-dots-2 i:nth-child(-n+2), .osc-dots-3 i { forced-color-adjust: none; background: CanvasText; } }
`;
