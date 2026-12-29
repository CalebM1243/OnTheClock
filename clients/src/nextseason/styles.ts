/** The early picks page's styles, over the stats page's frame and cards. */
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";

export const NEXT_SEASON_CSS =
  `
#app { height: auto; display: block; }
.ots-card h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-lg); line-height: 1.25; }
.ot-chips .otns-chip { min-width: 44px; padding: 0 var(--ot-space-2); }
.otns-rounds { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); margin-top: var(--ot-space-3); }
@media (min-width: 900px) { .otns-rounds { grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; } }
.otns-rounds .otns-round { margin: 0; }
.otns-bar { display: flex; flex-wrap: wrap; gap: var(--ot-space-2) var(--ot-space-4); }
.otns-notes p { margin: 0 0 var(--ot-space-1); }
.otns-notes a { display: inline-flex; align-items: center; min-height: 44px; }
.otns-movers { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); }
@media (min-width: 760px) { .otns-movers { grid-template-columns: 1fr 1fr; } }
.otns-list, .otns-mover-list { list-style: none; margin: 0; padding: 0; }
/* Rows wrap: with large text on a small phone the numbers go under the name. */
.otns-list li, .otns-mover-list li { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-1) var(--ot-space-3); min-height: 56px; border-bottom: 1px solid var(--ot-line); }
.otns-list li { padding: var(--ot-space-2) 0; }
.otns-who, .otns-mover-list .otns-name { flex: 1 1 9em; }
.otns-list li:last-child, .otns-mover-list li:last-child { border-bottom: 0; }
.otns-list li[data-yours="true"] { box-shadow: inset 3px 0 0 var(--ot-accent-mark); padding-left: var(--ot-space-2); }
.otns-place { min-width: 2.5ch; color: var(--ot-muted); font-variant-numeric: tabular-nums; text-align: right; }
.otns-who { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otns-who small, .otns-went { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otns-name { font-weight: 650; }
.otns-yours { margin-left: var(--ot-space-2); padding: 0 var(--ot-space-2); border: 1px solid var(--ot-accent-mark); border-radius: var(--ot-radius-md); color: var(--ot-accent-text); font-style: normal; font-size: var(--ot-text-xs); }
.otns-nums { display: flex; flex-direction: column; align-items: flex-end; margin-left: auto; font-variant-numeric: tabular-nums; }
.otns-nums small { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otns-went { margin-left: auto; font-variant-numeric: tabular-nums; }
` + PLAYER_PIC_CSS;
