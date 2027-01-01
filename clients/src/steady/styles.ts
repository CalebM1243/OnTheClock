/** The Steady page's styles, over the dashboard's frame and cards. */
export const STEADY_CSS = `
.ostd-positions { margin-bottom: var(--ot-space-3); }
@media (max-width: 520px) { div.ostd-positions { display: flex; flex-wrap: wrap; align-self: stretch; } div.ostd-positions button { flex: 1 1 0; min-width: max-content; padding: 0 var(--ot-space-1); } }
.ostd-who { display: flex; align-items: center; gap: var(--ot-space-3); margin-bottom: var(--ot-space-2); }
.ostd-name { min-width: 0; }
.ostd-season { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-2) var(--ot-space-3); margin: var(--ot-space-2) 0; }
.ostd-season h2 { margin: 0; font-size: var(--ot-text-lg); }
.ostd-key a { display: inline-flex; align-items: center; min-height: 44px; }
.ostd-check input { width: 24px; height: 44px; margin: 0; accent-color: var(--ot-accent-mark); }
.ostd-choices { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2) var(--ot-space-6); margin: var(--ot-space-2) 0; }
.ostd-choices select, .ostd-check { min-height: 44px; font: inherit; }
.ostd-check { display: inline-flex; align-items: center; gap: var(--ot-space-2); }
.ostd-team { font-weight: 650; margin: var(--ot-space-2) 0; }
.ostd-key { margin: var(--ot-space-2) 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ostd-list { list-style: none; margin: 0 0 var(--ot-space-3); padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ots-card.ostd-row { margin: 0; min-width: 0; }
.ots-card.ostd-row h2 { margin: 0; font-size: var(--ot-text-lg); overflow-wrap: anywhere; }
.ostd-mine { margin-left: var(--ot-space-2); padding: 0 7px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-pill); font-size: var(--ot-text-xs); font-weight: 600; }
.ostd-under { margin: 2px 0 var(--ot-space-2); color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.ostd-strip { position: relative; height: 24px; margin: 0 6px; border-bottom: 1px solid var(--ot-line); }
.ostd-strip i { position: absolute; }
.ostd-usual { top: 5px; height: 14px; min-width: 2px; border-radius: var(--ot-radius-sm); background: var(--ot-line-strong); opacity: 0.55; }
.ostd-dot { top: 7px; width: 10px; height: 10px; margin-left: -5px; box-sizing: border-box; border-radius: 50%; background: var(--ot-accent-mark); border: 2px solid var(--ot-accent-mark); }
.ostd-strip .ostd-few { background: transparent; }
.ostd-marks { list-style: none; display: flex; flex-wrap: wrap; gap: 2px var(--ot-space-4); margin: var(--ot-space-2) 0 0; padding: 0; font-size: var(--ot-text-sm); }
.ostd-games > summary { min-height: 44px; display: flex; align-items: center; cursor: pointer; font-size: var(--ot-text-sm); color: var(--ot-muted); }
.ostd-games table { border-collapse: collapse; font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.ostd-games th, .ostd-games td { padding: 2px var(--ot-space-4) 2px 0; text-align: left; }
`;
