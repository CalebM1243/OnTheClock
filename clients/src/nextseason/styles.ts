/** The early picks page's styles, over the stats page's frame and cards. */
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";

export const NEXT_SEASON_CSS =
  `
#app { height: auto; display: block; }
.ots-card h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-lg); line-height: 1.25; }
.otns-bar { display: flex; flex-wrap: wrap; gap: var(--ot-space-2) var(--ot-space-4); }
.otns-notes p { margin: 0 0 var(--ot-space-1); }
.otns-movers { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); }
@media (min-width: 760px) { .otns-movers { grid-template-columns: 1fr 1fr; } }
.otns-list, .otns-mover-list { list-style: none; margin: 0; padding: 0; }
.otns-list li, .otns-mover-list li { display: grid; align-items: center; gap: var(--ot-space-3); min-height: 56px; border-bottom: 1px solid var(--ot-line); }
.otns-list li { grid-template-columns: 2.5ch auto minmax(0, 1fr) auto; padding: var(--ot-space-2) 0; }
.otns-mover-list li { grid-template-columns: auto minmax(0, 1fr) auto; }
.otns-list li:last-child, .otns-mover-list li:last-child { border-bottom: 0; }
.otns-list li[data-yours="true"] { box-shadow: inset 3px 0 0 var(--ot-accent-mark); padding-left: var(--ot-space-2); }
.otns-place { color: var(--ot-muted); font-variant-numeric: tabular-nums; text-align: right; }
.otns-who { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otns-who small, .otns-went { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otns-name { font-weight: 650; }
.otns-yours { margin-left: var(--ot-space-2); padding: 0 var(--ot-space-2); border: 1px solid var(--ot-accent-mark); border-radius: var(--ot-radius-md); color: var(--ot-accent-text); font-style: normal; font-size: var(--ot-text-xs); }
.otns-nums { display: flex; flex-direction: column; align-items: flex-end; font-variant-numeric: tabular-nums; }
.otns-nums small { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otns-went { font-variant-numeric: tabular-nums; }
` + PLAYER_PIC_CSS;
