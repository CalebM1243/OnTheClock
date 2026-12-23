/** The dynasty trade page's styles, over the stats page's frame and cards. */
export const DYNASTY_CSS = `
#app { height: auto; display: block; }
.ots-card h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-lg); line-height: 1.25; }
.ots-card h3 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-sm); font-weight: 650; color: var(--ot-text-2); }
.ots-card { background: transparent; border-radius: var(--ot-radius-md); }
.ots-head { margin: 0 0 var(--ot-space-4); }
.ots-card h2.ots-head-kicker { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-xs); font-weight: 700; letter-spacing: .1em; text-transform: uppercase; color: var(--ot-accent); }
.ots-headline { margin: 0; font-size: var(--ot-text-xl); line-height: 1.25; font-weight: 650; letter-spacing: -0.01em; text-wrap: balance; max-width: 40ch; }
.ots-head-sub { margin: var(--ot-space-2) 0 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-fold > summary { color: var(--ot-muted); font-size: var(--ot-text-xs); letter-spacing: .04em; }
.otdy-formats { display: flex; gap: var(--ot-space-2); }
.otdy-formats button { min-height: 44px; padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-pill); border: 1px solid var(--ot-line); background: transparent; color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otdy-formats button[aria-pressed="true"] { background: var(--ot-raised); border-color: var(--ot-text-2); color: var(--ot-text); }
.otdy-sides { display: grid; grid-template-columns: 1fr; gap: var(--ot-space-4); }
@media (min-width: 760px) { .otdy-sides { grid-template-columns: 1fr 1fr; } }
.otdy-side { background: transparent; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); padding: var(--ot-space-3) var(--ot-space-4); display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
.otdy-items { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otdy-items li { display: grid; grid-template-columns: 1fr auto auto; align-items: center; gap: var(--ot-space-3); border-bottom: 1px solid var(--ot-line); }
.otdy-items strong, .otdy-found strong { color: var(--ot-text); font-variant-numeric: tabular-nums; }
.otdy-items small, .otdy-found small { color: var(--ot-muted); }
.otdy-items button { min-width: 44px; min-height: 44px; border-radius: var(--ot-radius-md); border: 1px solid transparent; background: transparent; color: var(--ot-muted); font: inherit; cursor: pointer; }
.otdy-items button:hover { color: var(--ot-text); border-color: var(--ot-line); }
.otdy-search label, .otdy-pick label, .otdy-filters label { display: flex; flex-direction: column; gap: 4px; font-size: var(--ot-text-xs); font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--ot-muted); }
.otdy-search input, .otdy-pick select, .otdy-filters input, .otdy-filters select { min-height: 44px; padding: 0 10px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line); background: transparent; color: var(--ot-text); font: inherit; font-size: var(--ot-text-md); letter-spacing: 0; text-transform: none; font-weight: 400; }
.otdy-pick label, .otdy-pick select, .otdy-filters label { min-width: 0; }
.otdy-pick select, .otdy-search input { width: 100%; box-sizing: border-box; }
.otdy-found { list-style: none; margin: 6px 0 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
.otdy-found button { width: 100%; min-height: 40px; text-align: left; padding: 0 10px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line); background: var(--ot-surface); color: var(--ot-text); font: inherit; cursor: pointer; }
.otdy-pick { display: grid; grid-template-columns: repeat(3, 1fr) auto; gap: var(--ot-space-2); align-items: end; }
@media (max-width: 520px) { .otdy-pick { grid-template-columns: 1fr 1fr; } }
.otdy-pick button, .otdy-check { min-height: 44px; padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-raised); color: var(--ot-text); font: inherit; font-size: var(--ot-text-sm); font-weight: 650; cursor: pointer; }
.otdy-check { margin-top: var(--ot-space-4); background: var(--ot-accent); border-color: var(--ot-accent); color: var(--ot-accent-ink); }
.otdy-pick button:disabled, .otdy-check:disabled { opacity: .5; cursor: not-allowed; }
.otdy-verdict { margin-top: var(--ot-space-4); padding: var(--ot-space-4) 0 0; border-top: 1px solid var(--ot-line); }
.otdy-headline { margin: 0 0 var(--ot-space-3); font-size: var(--ot-text-xl); line-height: 1.25; font-weight: 650; letter-spacing: -0.01em; }
.otdy-bars { display: flex; flex-direction: column; gap: 6px; margin: 0 0 var(--ot-space-3); max-width: 560px; }
.otdy-barrow { display: grid; grid-template-columns: 64px 1fr 40px; align-items: center; gap: var(--ot-space-3); font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.otdy-barrow b { text-align: right; color: var(--ot-text); font-variant-numeric: tabular-nums; }
.otdy-bartrack { height: 8px; border-radius: 2px; background: var(--ot-line); overflow: hidden; }
.otdy-bartrack i { display: block; height: 100%; background: var(--ot-accent); border-radius: 2px; }
.otdy-barrow:nth-child(2) .otdy-bartrack i { background: var(--ot-pos-wr); }
.otdy-filters { display: grid; grid-template-columns: 1fr auto; gap: var(--ot-space-2); margin-bottom: var(--ot-space-3); }
.otdy-curve { position: relative; width: 100%; touch-action: pan-y; }
.otdy-curve svg { display: block; max-width: 100%; }
.otdy-tick { fill: var(--ot-muted); font-size: 12px; font-variant-numeric: tabular-nums; }
.otdy-area { fill: var(--ot-accent); opacity: .1; }
.otdy-line { fill: none; stroke: var(--ot-accent); stroke-width: 2; stroke-linejoin: round; }
.otdy-cross { stroke: var(--ot-muted); stroke-dasharray: 3 3; }
.otdy-dot { fill: var(--ot-accent); stroke: var(--ot-bg); stroke-width: 2; }
.otdy-tip { position: absolute; top: 6px; z-index: 2; pointer-events: none; display: flex; flex-direction: column; gap: 2px; min-width: 150px; padding: var(--ot-space-2) var(--ot-space-3); border-radius: 6px; background: var(--ot-raised); border: 1px solid var(--ot-line-strong); box-shadow: 0 6px 20px rgba(0,0,0,.45); font-size: var(--ot-text-xs); color: var(--ot-text-2); }
.otdy-tip strong { color: var(--ot-text); font-size: var(--ot-text-sm); }
.otdy-tip b { color: var(--ot-accent); font-variant-numeric: tabular-nums; }
.otdy-pos { font-size: var(--ot-text-xs); font-weight: 700; padding: 1px 6px; border-radius: 4px; background: var(--ot-line); color: var(--ot-bg); }
.otdy-pos-QB { background: var(--ot-pos-qb); } .otdy-pos-RB { background: var(--ot-pos-rb); } .otdy-pos-WR { background: var(--ot-pos-wr); } .otdy-pos-TE { background: var(--ot-accent); }
.otdy-valcell { white-space: nowrap; }
.otdy-bar { display: inline-block; vertical-align: middle; width: 80px; height: 4px; margin-right: var(--ot-space-2); border-radius: 2px; background: var(--ot-line); overflow: hidden; }
.otdy-bar i { display: block; height: 100%; background: var(--ot-accent); }
.otdy-formats button:focus-visible, .otdy-items button:focus-visible, .otdy-found button:focus-visible, .otdy-pick button:focus-visible, .otdy-check:focus-visible, .otdy-search input:focus-visible, .otdy-pick select:focus-visible, .otdy-filters input:focus-visible, .otdy-filters select:focus-visible, .ots-card table:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otdy-sub, .otdy-short { display: none; }
@media (max-width: 520px) {
  .otdy-wide, .otdy-bar { display: none; }
  .otdy-sub { display: block; color: var(--ot-muted); font-size: var(--ot-text-xs); }
  .otdy-long { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  .otdy-short { display: inline; }
  .ots-card table th, .ots-card table td { padding-left: 6px; padding-right: 6px; }
}
`;
