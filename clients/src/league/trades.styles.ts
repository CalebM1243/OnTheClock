import { BARS_CSS } from "./DivergingBars";
/** The Trades and pickups tab's own styles (after the league page's shared ones). */
export const TRADES_CSS = `${BARS_CSS}


.otl-up { color: var(--ot-good) !important; }
.otl-down { color: var(--ot-bad) !important; }
.otl-flat { color: var(--ot-muted) !important; }
.otl-tiles { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-3); grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); }
.otl-tile { display: flex; flex-direction: column; gap: 6px; align-items: flex-start; padding: var(--ot-space-4); border-radius: var(--ot-radius-md); background: var(--ot-raised); border: 1px solid var(--ot-line); }
.otl-tile .otl-gain { text-align: left; font-size: var(--ot-text-md); }
.otl-tile strong { font-size: var(--ot-text-md); }
.otl-tile-label { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 700; letter-spacing: .08em; text-transform: uppercase; }
.otl-chart { width: 100%; max-width: 760px; height: auto; display: block; }
.otl-avatars { display: inline-flex; }
.otl-avatars .otl-avatar + .otl-avatar { margin-left: -12px; }
.otl-avatar .op-lead { margin-right: 0; }
.otl-avatar { display: inline-flex; align-items: center; justify-content: center; width: 44px; height: 44px; border-radius: 50%; background: var(--ot-surface); flex: none; }
.otl-avatar-text { background: var(--ot-raised); box-shadow: inset 0 0 0 1px var(--ot-line-strong); display: inline-flex; align-items: center; justify-content: center; color: var(--ot-text); font-size: var(--ot-text-sm); font-weight: 700; box-sizing: border-box; }
.otl-pickup { grid-template-columns: auto 1fr auto; align-items: center; }
.otl-pickup-text { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.otl-trade { grid-template-columns: 1fr; gap: var(--ot-space-3); }
.otl-trade-head { display: flex; flex-wrap: wrap; gap: var(--ot-space-1) var(--ot-space-3); justify-content: space-between; align-items: baseline; }
.otl-gap { color: var(--ot-accent-text); font-weight: 700; font-variant-numeric: tabular-nums; }
.otl-sides { display: grid; gap: var(--ot-space-3); grid-template-columns: 1fr 1fr; }
@media (max-width: 640px) { .otl-sides { grid-template-columns: 1fr; } }
.otl-side { padding: var(--ot-space-3); border-radius: var(--ot-radius-md); background: var(--ot-surface); border: 1px solid var(--ot-line); }
.otl-side.otl-won { border-color: var(--ot-good-line); background: var(--ot-good-bg); }
.otl-side-head { display: flex; justify-content: space-between; gap: var(--ot-space-2); margin-bottom: 6px; }
.otl-team { font-weight: 700; }
.otl-side-label { margin: 6px 0 var(--ot-space-1) !important; color: var(--ot-muted); font-size: var(--ot-text-xs); text-transform: uppercase; letter-spacing: .06em; }
.otl-players { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.otl-players li { display: flex; align-items: center; gap: var(--ot-space-3); }
.otl-gave, .otl-nothing { margin: 0 !important; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otl-show-all { margin-top: var(--ot-space-3); }
`;
