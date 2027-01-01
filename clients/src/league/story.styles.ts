/** The Week recap tab's own styles (the cards and buttons come from the shared ones). */

import { LEAD_CSS } from "./lead.styles";
import { TWO_FROM, WIDE_FROM } from "../site/wide";
import { UPRIGHT } from "../ui/SiteNav";

export const STORY_CSS = `${LEAD_CSS}
/* An upright phone: the row that leads back says "Week recap", so the week stands at that
   row's right end and isn't a second title. In large text there is no room: under it. */
.otw-top { container-type: inline-size; }
@media ${UPRIGHT} {
  @container (min-width: 18em) {
    .otw-top .otl-headline:has(select) { justify-content: flex-end; width: max-content; margin: calc(-40px - var(--ot-space-3)) 0 0 auto; }
    .otw-top .otl-headline:has(select) h2 { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  }
}
.otl-game :is(h3, p) { margin: 0; overflow-wrap: anywhere; }
.otl-game h3 { font-size: var(--ot-text-base); }
.otw-lead .otl-game { gap: var(--ot-space-3); }
.otw-lead .otl-game h3 { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); line-height: 1.2; }
.otw-games > li { align-items: flex-start; }
@media (min-width: 900px) {
  .otw-games { display: grid; grid-template-columns: 1fr 1fr; column-gap: var(--ot-space-8); }
}
/* One column until there is room for two. The two sides scroll together: both are long. */
.otw-pair, .otw-col { display: contents; }
@media ${TWO_FROM} {
  .otw-pair.ots-beside { display: grid; }
  .otw-pair.ots-beside > :last-child { position: static; }
  .otw-pair.ots-beside > .otw-col { display: flex; flex-direction: column; gap: var(--ot-space-4); min-width: 0; }
  .otw-pair.ots-beside .otw-games { grid-template-columns: 1fr; }
}
@media ${WIDE_FROM} {
  /* Next week's games are names alone: two fit beside each other. */
  .otw-pair.ots-beside > .ots-card > .otw-games { grid-template-columns: 1fr 1fr; }
}
.otw-chop { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); align-items: center; }
.otw-chop p { flex: 1 1 200px; margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); line-height: 1.2; overflow-wrap: anywhere; }
.otw-awards .otl-team-words { display: flex; flex-direction: column; }
.otw-awards .otl-team-name { white-space: normal; overflow-wrap: anywhere; line-height: 1.25; }
.otw-awards .op-lead { margin: 0; }
/* Side by side and as wide as the card on a phone; words to copy by hand get a line of their own. */
@media (max-width: 759.98px) { .otw-lead .otw-copy > .ot-btn { flex: 1 1 auto; } }
.otw-copy textarea { flex: 1 0 100%; }
.otw-nfl { display: inline-flex; align-items: center; gap: var(--ot-space-1); min-height: 44px; margin-top: var(--ot-space-2); font-size: var(--ot-text-sm); font-weight: 600; text-decoration: none; }
.otw-nfl svg { width: 18px; height: 18px; }
.otw-copied { color: var(--ot-muted); font-size: var(--ot-text-sm); } .otw-copied:empty { display: none; }
.otw-lead .otw-copy { margin-top: var(--ot-space-4); }
.otl-more + .otw-copy { margin-top: var(--ot-space-3); }
.otw-said { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); align-items: center; }
.otw-copy .otl-refresh { min-height: 44px; }
.otw-copy .ots-cardshare-open { margin: 0; }
.otw-copy { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); align-items: center; }
.otl-game .otw-open { align-self: flex-start; min-height: 44px; }
/* Paper keeps the recap as it was: no lineups, opened or not. */
@media print { .otl-game :is(.otw-open, .otw-past) { display: none; } }
.otw-chat { white-space: pre-wrap; background: var(--ot-inset); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); padding: var(--ot-space-3); margin: var(--ot-space-3) 0; overflow-wrap: anywhere; }
/* Next week's games are two names each: beside each other where there is one column. */
@media (max-width: 899.98px) {
  .otw-ahead > li { align-items: center; }
  .otw-ahead .otl-game { display: grid; grid-template-columns: repeat(auto-fit, minmax(8.5em, 1fr)); align-items: center; gap: var(--ot-space-3); }
  .otw-ahead .otl-team-name { white-space: normal; overflow-wrap: anywhere; line-height: 1.25; }
}
.otw-link { flex-basis: 100%; display: flex; flex-direction: column; align-items: flex-start; gap: 8px; }
.otw-link input[type="text"] { width: 100%; min-height: 44px; box-sizing: border-box; }
.otw-link label { display: flex; align-items: center; gap: 8px; min-height: 44px; overflow-wrap: anywhere; }
`;
