/** The off-season page (OffSeason.tsx): its lead card and its two lists. The rows are the
 * More list's own; a row that leaves the page is a link and looks the same. */
import { CLUB_LINK_CSS } from "../site/ClubLink";
import { TWO_FROM } from "../site/wide";

export const OFF_SEASON_CSS = `${CLUB_LINK_CSS}
.otl-off-lead { display: flex; flex-direction: column; align-items: stretch; gap: var(--ot-space-3); }
.otl-off-lead h2 { margin: 0; font-size: var(--ot-text-xl); }
.otl-off-lead > .ot-btn { align-self: stretch; text-align: center; }
.otl-off-lead p { margin: 0; }
.otl-off-wait { min-height: 236px; }
.otl-off-text { color: var(--ot-text-2); }
.otl-off-finish { font-family: var(--ot-font-head); font-size: min(var(--ot-text-xl), 11vw); line-height: 1.15; }
.otl-off-champion { display: flex; align-items: center; gap: var(--ot-space-3); border-top: 1px solid var(--ot-line); padding-top: var(--ot-space-3); }
.otl-news { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-news h2 { display: flex; align-items: center; gap: var(--ot-space-2); margin: 0; }
.otl-news-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--ot-bad); }
.otl-news p { margin: 0; }
.otl-news[data-quiet] { flex-flow: row wrap; align-items: center; color: var(--ot-text-2); }
.otl-news-list { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 22rem), 1fr)); gap: var(--ot-space-2); }
.otl-news-list li { min-width: 0; overflow-wrap: anywhere; display: flex; flex-direction: column; gap: var(--ot-space-1); padding: var(--ot-space-2) var(--ot-space-3); border-radius: var(--ot-radius-md); background: var(--ot-inset); }
.otl-news-list li[data-mine] { box-shadow: inset 3px 0 0 var(--ot-good); }
.otl-news-whose { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otl-news-step { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.otl-off-cols { display: grid; gap: var(--ot-space-3); }
.otl-gap { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-gap h2 { margin: 0; }
.otl-gap p { margin: 0; }
.otl-gap-head { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); line-height: 1.25; }
.otl-gap-what { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-gap ul { list-style: none; margin: 0; padding: 0; }
.otl-gap li { display: grid; grid-template-columns: minmax(0, 1fr) auto; column-gap: var(--ot-space-3); padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); }
.otl-gap li.otl-gap-go { display: block; padding: 0; }
.ots-frame .otl-gap-go > button { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; align-items: center; column-gap: var(--ot-space-3); width: 100%; min-height: 44px; padding: var(--ot-space-2) 0; border: 0; border-radius: 0; background: none; color: var(--ot-text); font: inherit; text-align: left; white-space: normal; cursor: pointer; }
.ots-frame .otl-gap-luck { align-self: flex-start; display: inline-flex; align-items: center; gap: var(--ot-space-1); min-height: 44px; padding: 0; border: 0; background: none; color: var(--ot-text); font: inherit; text-align: left; white-space: normal; cursor: pointer; }
.otl-gap-name { display: flex; flex-wrap: wrap; align-items: baseline; column-gap: var(--ot-space-2); }
.otl-gap-name small { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-gap-points { font-variant-numeric: tabular-nums; }
.otl-gap-points[data-tone="good"] { color: var(--ot-good); }
.otl-gap-points[data-tone="bad"] { color: var(--ot-bad); }
.otl-gap-note { grid-column: 1 / -1; color: var(--ot-text-2); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otl-winter { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-winter :is(h2, p) { margin: 0; }
.otl-winter > p { color: var(--ot-text-2); }
.otl-winter-worth { min-height: 360px; box-sizing: border-box; }
.otl-winter .otl-winter-sum { display: flex; gap: var(--ot-space-5); }
.otl-winter-sum .otl-fig { align-items: flex-start; }
.otl-winter ul { list-style: none; margin: 0; padding: 0; }
.otl-winter li + li { border-top: 1px solid var(--ot-line); }
.otl-winter .otl-gap-links { margin-top: auto; }
.otl-still { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-still :is(h2, h3, p) { margin: 0; }
.otl-still h3 { font-size: var(--ot-text-sm); color: var(--ot-muted); }
.otl-still p { color: var(--ot-text-2); }
.otl-still .otl-still-wait { min-height: calc(var(--games) * 44px + var(--ot-space-6)); }
.otl-still ul { list-style: none; margin: 0; padding: 0; }
.otl-still li { display: flex; flex-wrap: wrap; align-items: center; gap: 0 var(--ot-space-2); min-height: 44px; box-sizing: border-box; border-top: 1px solid var(--ot-line); }
.otl-still-club { display: inline-flex; align-items: center; gap: var(--ot-space-1); font-variant-numeric: tabular-nums; }
.ots-frame .otl-still .ot-club { gap: var(--ot-space-1); color: var(--ot-text); text-decoration: none; }
.otl-still-club[data-lost] :is(strong, b) { color: var(--ot-muted); font-weight: 400; }
.otl-still-nologo { display: block; width: 24px; height: 24px; }
.otl-still :is(.otl-still-at, .otl-still-state) { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-still-state { margin-left: auto; text-align: right; }
.otl-still .otl-gap-links { margin-top: auto; }
.otl-gap-links { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.ots-frame .otl-off .otl-menu li > a, .ots-frame .otl-off .otl-menu li > button { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 60px; padding: var(--ot-space-2) 0; box-sizing: border-box; border-bottom: 1px solid var(--ot-line); color: var(--ot-text); text-decoration: none; }
.ots-frame .otl-off .otl-menu li:last-child > * { border-bottom: 0; }
.otl-off .otl-menu { gap: var(--ot-space-2); }
/* Large text on a small phone: the words need the picture's room. */
.otl-off .otl-menu ul { container-type: inline-size; }
@container (max-width: 10em) { .otl-off .otl-menu-tile { display: none; } }
@media (min-width: 700px) {
.otl-off-lead > .ot-btn { align-self: flex-start; }
}
/* The Off-season page alone: the recap and the closed tabs share its rows, not its columns
   (#3214). Cards two to a line, whichever the league has; one left over takes the line. The
   two lists stand last, side by side. */
@media ${TWO_FROM} {
  .otl-page.otl-off-two { flex-flow: row wrap; gap: var(--ot-space-4); }
  .otl-off-two > * { flex: 1 1 calc(50% - var(--ot-space-4)); min-width: 0; box-sizing: border-box; }
  .otl-off-two > .otl-news[data-quiet] { flex-basis: 100%; }
  .otl-off-two > style { display: none; }
  .otl-off-two > .otl-off-cols { flex-basis: 100%; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-4); align-items: start; }
}
/* Two cards side by side: one row under another in each, as on a phone. The More list's
   four columns would leave a word a line. */
@media (min-width: 900px) {
.otl-off .otl-menu.otl-menu { gap: var(--ot-space-2); padding: var(--ot-space-4); }
.otl-off .otl-menu ul { display: flex; margin: 0; }
.ots-frame .otl-off .otl-menu li > button { height: auto; border-radius: 0; }
.ots-frame .otl-off .otl-menu li > button:hover { background: none; }
.otl-off .otl-menu-go { display: inline-flex; }
.otl-off .otl-menu-text { justify-content: center; }
}
.ots-new-season { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ots-new-season p { margin: 0; }
@media (hover: hover) { .ots-frame .otl-off .otl-menu :is(a, button):hover strong, .ots-frame .otl-gap-go > button:hover .otl-gap-name strong, .ots-frame .otl-gap-luck:hover { text-decoration: underline; } }
`;
