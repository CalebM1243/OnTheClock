import { BARS_CSS } from "./DivergingBars";
/** The Trades and pickups tab's own styles (after the league page's shared ones). */
export const TRADES_CSS = `${BARS_CSS}

.otl-explain { border-left: 4px solid #ffb224; }
.otl-up { color: #4ade80 !important; }
.otl-down { color: #ff8a7a !important; }
.otl-flat { color: #a7b1bf !important; }
.otl-tiles { list-style: none; margin: 0; padding: 0; display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); }
.otl-tile { display: flex; flex-direction: column; gap: 6px; align-items: flex-start; padding: 14px; border-radius: 14px; background: linear-gradient(145deg, #1a2330, #0f1318); border: 1px solid #2f3b4b; }
.otl-tile .otl-gain { text-align: left; font-size: 18px; }
.otl-tile strong { font-size: 17px; }
.otl-tile-label { color: #ffd27a; font-size: 12px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; }
.otl-chart { width: 100%; height: auto; display: block; }
.otl-avatars { display: inline-flex; }
.otl-avatars .otl-avatar + .otl-avatar { margin-left: -12px; }
.otl-avatar { width: 44px; height: 44px; border-radius: 50%; object-fit: cover; object-position: top; background: #2a323d; border: 2px solid #0f1318; flex: none; }
.otl-avatar-text { display: inline-flex; align-items: center; justify-content: center; color: #eef1f5; font-size: 14px; font-weight: 700; box-sizing: border-box; }
.otl-pickup { grid-template-columns: auto 1fr auto; align-items: center; }
.otl-pickup-text { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.otl-trade { grid-template-columns: 1fr; gap: 10px; }
.otl-trade-head { display: flex; flex-wrap: wrap; gap: 4px 12px; justify-content: space-between; align-items: baseline; }
.otl-gap { color: #ffd27a; font-weight: 700; font-variant-numeric: tabular-nums; }
.otl-sides { display: grid; gap: 10px; grid-template-columns: 1fr 1fr; }
@media (max-width: 640px) { .otl-sides { grid-template-columns: 1fr; } }
.otl-side { padding: 10px; border-radius: 10px; background: #151b23; border: 1px solid #2a323d; }
.otl-side.otl-won { border-color: #2f7d4f; background: #12211a; }
.otl-side-head { display: flex; justify-content: space-between; gap: 8px; margin-bottom: 6px; }
.otl-team { font-weight: 700; }
.otl-side-label { margin: 6px 0 4px !important; color: #a7b1bf; font-size: 12px; text-transform: uppercase; letter-spacing: .06em; }
.otl-players { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.otl-players li { display: flex; align-items: center; gap: 10px; }
.otl-gave, .otl-nothing { margin: 0 !important; color: #cfd6df; font-size: 14px; }
.otl-show-all { margin-top: 12px; }
`;
