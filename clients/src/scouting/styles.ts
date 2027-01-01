/** The scouting page's styles, over the league page's frame, form and tables. */
export const SCOUTING_CSS = `
.osc-form { grid-template-columns: 1fr auto; }
@media (max-width: 640px) { .osc-form { grid-template-columns: 1fr; } }
.osc-notes { margin: var(--ot-space-2) 0 0; padding-left: 20px; color: var(--ot-text-2); font-size: var(--ot-text-base); }
.osc-notes li + li { margin-top: 4px; }
.ots-card h2.osc-headline { margin: 0; font-size: var(--ot-text-xl); line-height: 1.25; font-weight: 650; letter-spacing: -0.01em; }
.osc-fold { margin-top: var(--ot-space-2); }
.osc-fold > summary, .osc-nopattern > summary { color: var(--ot-muted); font-size: var(--ot-text-xs); cursor: pointer; }
.osc-mates { padding-top: 0; padding-bottom: 0; }
.osc-mates ul { list-style: none; margin: 0; padding: 0; min-width: 0; }
.osc-mates li + li, .osc-mates ul + ul { border-top: 1px solid var(--ot-line); }
.osc-mates ul:empty { display: none; }
/* Two columns: draft order down the first, then down the second. */
@media (min-width: 900px) { .osc-mates { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--ot-space-8); align-items: start; } .osc-mates ul + ul { border-top: 0; } .osc-mates .osc-rounds { grid-template-columns: minmax(0, 1fr); } }
.ots-frame .osc-row { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 56px; box-sizing: border-box; padding: var(--ot-space-2) 0; line-height: 1.3; color: var(--ot-text); }
summary.osc-row .osc-slot { margin-left: -10px; }
.osc-slot { flex: none; min-width: 26px; text-align: center; color: var(--ot-text-2); font: 700 var(--ot-text-lg)/1 var(--ot-font-head); font-variant-numeric: tabular-nums; }
.osc-who { flex: 1; min-width: 0; }
.ots-card .osc-who h2 { margin: 0; font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); letter-spacing: 0; overflow-wrap: anywhere; }
.osc-under { display: flex; flex-wrap: wrap; align-items: center; gap: 0 var(--ot-space-2); margin-top: 2px; font-size: var(--ot-text-xs); color: var(--ot-muted); }
.osc-own { display: block; color: var(--ot-text-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } details[open] .osc-own { display: none; }
.ots-card .osc-open .omn h3 { margin: 0; }
.osc-mate { position: relative; } .osc-mate:has(> .osc-top) .osc-row { padding-right: 92px; }
.osc-top { position: absolute; top: 0; right: 0; height: 56px; display: flex; align-items: center; gap: var(--ot-space-2); pointer-events: none; } .osc-top .ot-tap { pointer-events: auto; } .osc-top b { min-width: 36px; text-align: right; font-weight: 650; font-variant-numeric: tabular-nums; }
.osc-open { display: flex; flex-direction: column; gap: var(--ot-space-3); padding: var(--ot-space-1) 0 var(--ot-space-4); }
.osc-dots { display: inline-flex; gap: 3px; }
@media (max-width: 640px) { .osc-dots { display: none; } }
.osc-dots i { width: 14px; height: 4px; border-radius: 2px; background: var(--ot-line-strong); }
.osc-dots-1 i:nth-child(-n+1), .osc-dots-2 i:nth-child(-n+2), .osc-dots-3 i { background: var(--ot-accent-mark); }
.osc-habits { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; font-size: var(--ot-text-base); color: var(--ot-text); }
.osc-habits li { padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); line-height: 1.4; }
.ots-card .osc-quiet { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.osc-nopattern > summary { display: flex; align-items: center; gap: 4px; line-height: 1.4; }
.osc-tag { display: inline-block; padding: 0 7px; margin-right: 4px; border-radius: var(--ot-radius-pill); border: 1px solid var(--ot-line-strong); color: var(--ot-text-2); font-size: var(--ot-text-xs); font-weight: 600; }
.ots-card .osc-early h3 { margin: 0; }
.osc-rounds { list-style: none; margin: var(--ot-space-3) 0 0; padding: 0; display: grid; gap: var(--ot-space-4) var(--ot-space-8); font-size: var(--ot-text-sm); }
@media (min-width: 900px) { .osc-rounds { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.ots-card .osc-rounds h4 { margin: 0 0 var(--ot-space-2); color: var(--ot-accent-text); font-variant-numeric: tabular-nums; }
.osc-likely { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 9px; }
.osc-lp { display: grid; grid-template-columns: auto minmax(0, 1fr) 40px; align-items: center; gap: 3px var(--ot-space-2); } .osc-lp .op-pic, .osc-likely b { grid-row: 1 / span 2; } .osc-likely b { grid-column: 3; }
/* A thumb needs a taller row; the gap gives up what the row takes. */
@media (pointer: coarse) { .osc-likely { gap: 3px; } .osc-lp { min-height: 40px; align-content: center; } }
.osc-lp-name { overflow-wrap: anywhere; line-height: 1.3; }
.osc-lp-name small { display: inline-block; margin-left: 2px; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.osc-lp-bar { grid-area: 2 / 2; height: 3px; border-radius: 2px; background: var(--ot-line); overflow: hidden; }
.osc-lp-bar i { display: block; height: 100%; background: var(--ot-accent-mark); }
.osc-likely b { text-align: right; font-variant-numeric: tabular-nums; font-weight: 650; }
.osc-likely .osc-lp:first-child .osc-lp-name { font-weight: 650; } .osc-likely .osc-lp:not(:first-child) { color: var(--ot-text-2); }
.osc-first h2 { margin: 0 0 var(--ot-space-3); font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.osc-first h2:has(+ .osc-why) { margin-bottom: var(--ot-space-1); } .osc-why { margin: 0 0 var(--ot-space-3); color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.osc-first ol { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(max(34%, 6 * var(--ot-text-lg)), 1fr)); gap: var(--ot-space-2); }
@media (min-width: 900px) { .osc-first ol { grid-template-columns: repeat(var(--across, 5), minmax(0, 1fr)); } }
.osc-first li { display: grid; align-content: start; grid-template-columns: auto minmax(0, 1fr); gap: 10px; align-items: center; padding: 10px 12px 12px; border-radius: var(--ot-radius-lg); background: linear-gradient(160deg, color-mix(in srgb, color-mix(in srgb, var(--team) 46%, var(--ot-surface)) var(--ot-team-wash), var(--ot-surface)), color-mix(in srgb, color-mix(in srgb, var(--team) 10%, var(--ot-surface)) var(--ot-team-wash), var(--ot-surface)) 85%); box-shadow: var(--ot-card-shadow); }
.osc-first-pick { grid-column: 1 / -1; overflow-wrap: anywhere; font-size: var(--ot-text-xs); color: var(--ot-text-2); } .osc-first-pick b { margin-right: 4px; font: 700 var(--ot-text-md)/1 var(--ot-font-head); color: var(--ot-text); }
.osc-first-name { font: 700 var(--ot-text-lg)/1.05 var(--ot-font-head); overflow-wrap: anywhere; }
.osc-first-name small { display: block; margin-top: 4px; font: 500 var(--ot-text-sm)/1 var(--ot-font); color: var(--ot-text-2); font-variant-numeric: tabular-nums; }
@media (max-width: 360px) { .osc-first .op-pic { --d: 28px; } .osc-first-name { font-size: var(--ot-text-base); } }
.ots-card .osc-took h3 { margin: 0; }
.osc-took h4 { margin: var(--ot-space-3) 0 var(--ot-space-1); color: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.osc-took ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); font-size: var(--ot-text-sm); }
.osc-took li { display: flex; align-items: center; gap: var(--ot-space-2); }
.osc-took-name { flex: 1; min-width: 0; overflow-wrap: anywhere; line-height: 1.3; } .osc-took-name small { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.osc-took-at { flex: none; color: var(--ot-text-2); font-variant-numeric: tabular-nums; }
@media (pointer: coarse) { .osc-took li { min-height: 40px; } .osc-took ul { gap: 3px; } }
@media (forced-colors: active) { .osc-lp-bar, .osc-dots i { border: 1px solid; } .osc-lp-bar i, .osc-dots-1 i:nth-child(-n+1), .osc-dots-2 i:nth-child(-n+2), .osc-dots-3 i { forced-color-adjust: none; background: CanvasText; } }
`;
