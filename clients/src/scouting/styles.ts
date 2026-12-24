/** The scouting page's styles, over the league page's frame, form and tables. */
export const SCOUTING_CSS = `
.osc-form { grid-template-columns: 1fr auto; }
@media (max-width: 640px) { .osc-form { grid-template-columns: 1fr; } }
.osc-notes { margin: var(--ot-space-2) 0 0; padding-left: 20px; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.osc-notes li + li { margin-top: 4px; }
.ots-card.osc-summary { border: 0; border-bottom: 1px solid var(--ot-line); border-radius: 0; background: transparent; padding: var(--ot-space-3) 0 var(--ot-space-4); }
.ots-card h2.osc-kicker { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-xs); font-weight: 700; letter-spacing: .1em; text-transform: uppercase; color: var(--ot-accent-text); }
.osc-headline { margin: 0; font-size: var(--ot-text-xl); line-height: 1.25; font-weight: 650; letter-spacing: -0.01em; }
.osc-fold { margin-top: var(--ot-space-2); }
.osc-fold > summary, .osc-nopattern > summary { color: var(--ot-muted); font-size: var(--ot-text-xs); cursor: pointer; }
.osc-grid { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-4); grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); }
@media (max-width: 640px) { .osc-grid { grid-template-columns: 1fr; } }
.osc-grid > li { display: flex; min-width: 0; }
.osc-mate { display: flex; flex-direction: column; gap: var(--ot-space-3); width: 100%; background: transparent; border-radius: var(--ot-radius-md); }
.osc-mate-head { display: flex; flex-direction: column; gap: 2px; }
.ots-card .osc-mate-head h2 { margin: 0; font-size: var(--ot-text-lg); letter-spacing: -0.01em; overflow-wrap: anywhere; }
.osc-slot { color: var(--ot-accent-text); font-weight: 700; font-size: var(--ot-text-xs); letter-spacing: .1em; text-transform: uppercase; font-variant-numeric: tabular-nums; }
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
.osc-early th[scope="row"] { white-space: nowrap; color: var(--ot-accent-text); font-variant-numeric: tabular-nums; vertical-align: top; width: 44px; padding-top: var(--ot-space-3); }
.osc-early td { padding: var(--ot-space-2) 0; }
.osc-likely { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 5px; }
.osc-lp { display: grid; grid-template-columns: minmax(0, 1fr) 72px 40px; align-items: center; gap: var(--ot-space-2); }
.osc-lp-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.osc-lp-name small { margin-left: 6px; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.osc-lp-bar { height: 4px; border-radius: 2px; background: var(--ot-line); overflow: hidden; }
.osc-lp-bar i { display: block; height: 100%; background: var(--ot-accent-mark); }
.osc-likely b { text-align: right; font-variant-numeric: tabular-nums; font-weight: 650; }
`;
