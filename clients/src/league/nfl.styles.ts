/** The NFL games page's styles. */
import { CLUB_LINK_CSS } from "../site/ClubLink";
import { GOAL_CSS } from "./goal-line.styles";

export const NFL_CSS = `${GOAL_CSS}${CLUB_LINK_CSS}
/* The week and the two ways on share a line, so a phone shows the first game sooner. */
.otl-nfl-go { display: flex; flex-wrap: wrap; align-items: center; gap: 0 var(--ot-space-4); }
.ots-frame .otl-nfl-go > h2 { flex: 1 0 auto; margin: 0; }
.otl-nfl-go > a { display: inline-flex; align-items: center; min-height: 44px; font-size: var(--ot-text-sm); }
.ots-frame .otl-nfl h3 { margin: var(--ot-space-1) 0 var(--ot-space-2); }
.ots-frame .otl-nfl-list { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr)); align-items: start; gap: var(--ot-space-2); }
.ots-frame .otl-nfl-list > li { position: relative; min-width: 0; margin: 0; padding: var(--ot-space-1) var(--ot-space-3); }
/* The score's line: the state goes under the clubs where both don't fit (large text). */
.otl-nfl-top { display: flex; flex-wrap: wrap; align-items: center; gap: 0 var(--ot-space-2); }
.otl-nfl-clubs { display: flex; flex: 1 0 auto; flex-wrap: wrap; max-width: 100%; gap: 0 var(--ot-space-3); }
.otl-nfl-club { display: flex; flex: 1 1 40%; align-items: center; gap: var(--ot-space-2); min-height: 44px; }
.otl-nfl-club .ot-club { position: relative; z-index: 1; margin-inline: -8px; }
.otl-nfl-club img, .otl-nfl-nologo { flex: none; width: 28px; height: 28px; }
.otl-nfl-name { display: flex; flex-direction: column; font-weight: 600; line-height: 1.25; }
.otl-nfl-list small { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 400; white-space: nowrap; }
.otl-nfl-ball { display: inline-block; width: 8px; height: 8px; margin-left: var(--ot-space-1); border-radius: 50%; background: var(--ot-accent-mark); }
.otl-nfl-score { flex: none; margin-left: auto; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; font-variant-numeric: tabular-nums; }
.otl-nfl-club[data-behind="true"] :is(.otl-nfl-name, .otl-nfl-score) { color: var(--ot-muted); font-weight: 400; }
.otl-nfl-state { white-space: nowrap; display: flex; align-items: center; margin-left: auto; font-size: var(--ot-text-sm); text-align: right; }
.ots-card .otl-nfl-state > p { display: flex; flex-direction: column; margin: 0; line-height: 1.25; }
:is(#app, .ots-frame) .otl-nfl-open { display: grid; place-items: center end; width: 44px; height: 44px; margin: 0 -8px 0 -24px; padding: 0; border: 0; background: none; color: var(--ot-muted); cursor: pointer; }
.otl-nfl-open svg { width: 20px; height: 20px; }
/* The whole card opens the game; the clubs and the players on it stay above. */
.otl-nfl-open::after { content: ""; position: absolute; inset: 0; border-radius: var(--ot-radius-md); }
:is(#app, .ots-frame) .otl-nfl-open:focus-visible { outline: none; }
.otl-nfl-open:focus-visible::after { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
/* A pressed button shrinks (site/base.ts), which would take the card's area from under the finger. */
:is(#app, .ots-frame) .otl-nfl-open:active { transform: none; }
.otl-nfl-open:active::after { background: color-mix(in srgb, var(--ot-text) 9%, transparent); }
.ots-card .otl-nfl-near { margin: 0; color: var(--ot-accent-text); font-size: var(--ot-text-sm); font-weight: 700; }
/* A line for each side; one line for both where they fit it. */
.otl-nfl-sides { display: flex; flex-wrap: wrap; gap: 0 var(--ot-space-4); }
.ots-card .otl-nfl-men { display: flex; align-items: flex-start; gap: var(--ot-space-1); max-width: 100%; margin: 0; }
.ots-card .otl-nfl-men > ul { list-style: none; display: flex; flex: 1; min-width: 0; flex-wrap: wrap; align-items: center; gap: 0 var(--ot-space-2); margin: 0; padding: 0; }
.otl-nfl-men li { display: flex; align-items: center; margin: 0; min-height: 44px; font-size: var(--ot-text-sm); }
.otl-nfl-men li.ot-taps { z-index: 1; }
.otl-nfl-man { display: flex; flex-direction: column; line-height: 1.25; }
.otl-nfl-man b { font-variant-numeric: tabular-nums; }
.otl-nfl-whose { display: flex; flex: none; align-items: center; min-width: 2.9em; min-height: 44px; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-card .otl-nfl-bench { margin: 0 0 var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otl-nfl-bench .ot-tapname { position: relative; z-index: 1; }
.otl-nfl-weather a { display: inline-flex; align-items: center; min-height: 44px; }
`;
