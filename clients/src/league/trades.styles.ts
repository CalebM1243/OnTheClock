import { BARS_CSS } from "./DivergingBars";
/** The Trades and pickups tab's own styles (after the league page's shared ones). */
export const TRADES_CSS = `${BARS_CSS}
.otl-tiles { list-style: none; margin: 0; padding: 0; display: grid; }
.otl-tiles > li { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 60px; padding: 10px 0; min-width: 0; }
.otl-tiles > li + li { border-top: 1px solid var(--ot-line); }
.otl-tiles > li:first-child { padding-top: 0; }
.otl-tiles .ots-team { margin: 0 2px; }
.otl-tiles > li:last-child { padding-bottom: 0; }
@media (min-width: 700px) {
  .otl-tiles { grid-template-columns: 1fr 1fr; column-gap: var(--ot-space-6); }
  .otl-tiles > li:nth-child(2) { border-top: 0; padding-top: 0; }
  .otl-tiles > li:nth-last-child(2):nth-child(odd) { padding-bottom: 0; }
}
.otl-avatars { display: inline-flex; flex: none; }
.otl-avatars .otl-avatar + .otl-avatar { margin-left: -12px; }
.otl-avatar .op-lead { margin-right: 0; }
.otl-avatar { display: inline-flex; align-items: center; justify-content: center; width: 44px; height: 44px; border-radius: 50%; background: var(--ot-surface); flex: none; }
.otl-avatar-text { background: var(--ot-raised); box-shadow: inset 0 0 0 1px var(--ot-line-strong); color: var(--ot-text); font-size: var(--ot-text-sm); font-weight: 700; box-sizing: border-box; }
.otl-trades > .otl-trade { display: block; padding: var(--ot-space-4) 0; }
.otl-trade-head { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--ot-space-3); margin-bottom: var(--ot-space-3); }
.otl-trade-head .otl-fig { text-align: right; }
.otl-trade-head + .otl-note { margin: 0 0 var(--ot-space-4); }
.otl-trade-title { font-size: var(--ot-text-md); line-height: 1.25; overflow-wrap: anywhere; }
.otl-sides { display: grid; grid-template-columns: 1fr 1fr; }
.otl-side { min-width: 0; padding-right: var(--ot-space-3); }
.otl-side + .otl-side { padding: 0 0 0 var(--ot-space-3); border-left: 1px solid var(--ot-line); }
.otl-side-head { display: flex; align-items: center; gap: var(--ot-space-2); min-height: 38px; margin-bottom: var(--ot-space-1); font-size: var(--ot-text-sm); }
.ots-card .otl-side-label { margin: var(--ot-space-3) 0 var(--ot-space-1); color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 600; }
.otl-players { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.otl-players li { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; font-weight: 600; line-height: 1.25; overflow-wrap: anywhere; }
.ots-card .otl-gave { margin: 0; color: var(--ot-text-2); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otl-show-all { margin-top: var(--ot-space-3); }
`;
