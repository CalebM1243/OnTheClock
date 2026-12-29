/** The NFL games page's styles. */
import { CLUB_LINK_CSS } from "../site/ClubLink";
import { GOAL_CSS } from "./goal-line.styles";

export const NFL_CSS = `${GOAL_CSS}${CLUB_LINK_CSS}
.otl-nfl-standings { display: inline-flex; align-items: center; min-height: 44px; }
/* The two ways on share a line, so a phone shows the first game sooner. */
.otl-nfl-go { display: flex; flex-wrap: wrap; align-items: center; gap: 0 var(--ot-space-4); }
.otl-nfl > h3 { margin: var(--ot-space-4) 0 var(--ot-space-2); }
.ots-frame .otl-nfl-list { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr)); gap: var(--ot-space-3); }
.otl-nfl-list > li { min-width: 0; margin: 0; }
.otl-nfl-club { display: flex; align-items: center; gap: var(--ot-space-2); min-height: 44px; }
.otl-nfl-club .ot-club { margin-inline: -8px; }
.otl-nfl-club img, .otl-nfl-nologo { flex: none; width: 28px; height: 28px; }
.otl-nfl-name { flex: 1; min-width: 0; display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 var(--ot-space-2); font-weight: 600; }
.otl-nfl-name small { color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 400; }
.otl-nfl-score { flex: none; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; font-variant-numeric: tabular-nums; }
.otl-nfl-club[data-behind="true"] :is(.otl-nfl-name, .otl-nfl-score) { color: var(--ot-muted); font-weight: 400; }
.ots-card .otl-nfl-state { margin: var(--ot-space-1) 0 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-nfl-state b { color: var(--ot-text); }
.ots-card .otl-nfl-count { margin: var(--ot-space-3) 0 0; font-weight: 600; }
.ots-card .otl-nfl-men { display: flex; align-items: flex-start; gap: var(--ot-space-4); margin: var(--ot-space-2) 0 0; }
.ots-card .otl-nfl-men > ul { list-style: none; display: flex; flex: 1; min-width: 0; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2) var(--ot-space-4); margin: 0; padding: 0; }
.otl-nfl-men li { display: flex; align-items: center; gap: var(--ot-space-2); margin: 0; min-height: 44px; }
.otl-nfl-whose { display: flex; flex: none; align-items: center; min-width: 3.5em; min-height: 44px; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-card .otl-nfl-bench { margin: var(--ot-space-2) 0 0; color: var(--ot-muted); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otl-nfl-weather a { display: inline-flex; align-items: center; min-height: 44px; }
`;
