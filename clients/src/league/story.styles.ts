/** The Week recap tab's own styles (the cards and buttons come from the shared ones). */

import { TWO_FROM, WIDE_FROM } from "../site/wide";

export const STORY_CSS = `
.otl-game :is(h3, p) { margin: 0; overflow-wrap: anywhere; }
.otl-game h3 { font-size: var(--ot-text-base); }
.otw-lead .otl-game { gap: var(--ot-space-3); }
@media (min-width: 900px) { .otw-lead .otl-game { max-width: 640px; } }
.otw-lead .otl-game h3 { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); line-height: 1.2; }
.otw-games > li { align-items: flex-start; }
@media (min-width: 900px) {
  .otw-games { display: grid; grid-template-columns: 1fr 1fr; column-gap: var(--ot-space-8); }
  .otw-games > li:nth-child(2) { border-top: 0; padding-top: 0; }
}
/* One column until there is room for two. The two sides scroll together: both are long. */
.otw-pair, .otw-col { display: contents; }
@media ${TWO_FROM} {
  .otw-pair.ots-beside { display: grid; }
  .otw-pair.ots-beside > :last-child { position: static; }
  .otw-pair.ots-beside > .otw-col { display: flex; flex-direction: column; gap: var(--ot-space-4); min-width: 0; }
  .otw-pair.ots-beside .otw-games { grid-template-columns: 1fr; }
  .otw-pair.ots-beside .otw-games > li:nth-child(2) { border-top: 1px solid var(--ot-line); padding-top: 10px; }
}
@media ${WIDE_FROM} {
  /* Next week's games are names alone: two fit beside each other. */
  .otw-pair.ots-beside > .ots-card > .otw-games { grid-template-columns: 1fr 1fr; }
  .otw-pair.ots-beside > .ots-card > .otw-games > li:nth-child(2) { border-top: 0; padding-top: 0; }
}
.otw-chop { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); align-items: center; }
.otw-chop p { flex: 1 1 200px; margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); line-height: 1.2; overflow-wrap: anywhere; }
.otw-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otw-list li { overflow-wrap: anywhere; }
.otw-copy .otl-refresh { min-height: 44px; }
.otw-copy { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); align-items: center; }
.otw-chat { white-space: pre-wrap; background: var(--ot-inset); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); padding: var(--ot-space-3); margin: var(--ot-space-3) 0; overflow-wrap: anywhere; }
`;
