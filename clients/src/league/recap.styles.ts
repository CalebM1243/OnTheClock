import { WIDE_FROM } from "../site/wide";

/** The Season recap tab's own styles (after the league page's shared ones). One card look
 * for every award; the number says good (green) or bad (red), the first one leads. */
export const RECAP_CSS = `
.otr-recap .otl-headline { margin: 0; }
.otr-recap .otl-headline h2 { margin: 0; }
.otr-grid { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-3); }
@media (min-width: 700px) { .otr-grid { grid-template-columns: 1fr 1fr; } .otr-grid > li:first-child:nth-last-child(odd) { grid-column: 1 / -1; } }
/* Three across; the first award takes the room the last row would leave. */
@media ${WIDE_FROM} { .otr-grid { grid-template-columns: repeat(3, 1fr); } .otr-grid > li:first-child:nth-last-child(odd) { grid-column: auto; } .otr-grid > li:first-child:nth-last-child(3n + 2) { grid-column: span 2; } .otr-grid > li:first-child:nth-last-child(3n + 1) { grid-column: 1 / -1; } }
.otr-award { display: flex; align-items: center; gap: var(--ot-space-3); }
.otr-winner { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); line-height: 1.15; overflow-wrap: anywhere; }
.otr-award.otl-leadcard .otr-winner { font-size: var(--ot-text-xl); }
.otr-award.otl-leadcard .otl-fig-num { font-size: var(--ot-text-title); }
@media (max-width: 520px) { .otr-award.otl-leadcard .otl-fig-num { font-size: var(--ot-text-xl); } .otr-award.otl-leadcard .otr-winner { font-size: var(--ot-text-lg); } }
/* On a phone what was traded takes the card's whole width, under the winner and the number. */
@media (max-width: 520px) {
  .otr-award:has(> .ots-team) { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 2px var(--ot-space-3); }
  .otr-award:has(> .ots-team) .otl-team-words { display: contents; }
  .otr-award > .ots-team { grid-area: 1 / 1 / 3 / 2; }
  .otr-award > .ots-team ~ .otl-team-words > .otl-kicker { grid-area: 1 / 2; align-self: end; }
  .otr-award > .ots-team ~ .otl-team-words > .otr-winner { grid-area: 2 / 2; align-self: start; }
  .otr-award > .ots-team ~ .otl-fig { grid-area: 1 / 3 / 3 / 4; }
  .otr-award > .ots-team ~ .otl-team-words > .otl-team-sub { grid-column: 1 / -1; margin-top: var(--ot-space-1); }
}
.ots-card.otr-yours h3 { margin: 0; font-size: var(--ot-text-xl); }
.otr-yours .otl-teams { margin-top: var(--ot-space-4); }
@media (min-width: 700px) { .otr-yours .otl-teams { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); column-gap: var(--ot-space-6); } .otr-yours .otl-teams > li { border-top: 1px solid var(--ot-line); }
  .ots-frame .otr-yours .otl-teams.otl-teams > li { padding: 10px 0; } }
/* On a phone everyone's awards are the rows of one card. */
@media (max-width: 699px) {
  .otr-grid { gap: 0; padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-lg); background: var(--ot-surface); box-shadow: var(--ot-card-shadow); }
  .ots-frame .otr-grid > .otr-award { margin: 0; padding: var(--ot-space-3) 0; border: 0; border-radius: 0; background: none; box-shadow: none; }
  .otr-grid > .otr-award + .otr-award { border-top: 1px solid var(--ot-line); }
  .otr-grid > .otr-award .otr-winner { font-family: var(--ot-font); font-size: var(--ot-text-md); font-weight: 650; line-height: 1.25; }
}
.otr-recap { container-type: inline-size; }
@container (max-width: 30em) { .otr-grid.otr-grid { grid-template-columns: minmax(0, 1fr); } }
/* Large text: the number under the winner, or both are cut in the middle of words. */
@container (max-width: 17em) {
  .otr-award.otr-award:has(> .ots-team) { grid-template-columns: auto minmax(0, 1fr); }
  .otr-award.otr-award > .ots-team ~ .otl-fig { grid-area: 3 / 2; text-align: left; }
}
.otr-recap .otl-note { color: var(--ot-muted); font-size: var(--ot-text-base); margin: 0; }
/* The line that says "Copied" holds no room until it says something. */
.otr-share > [role="status"]:empty { margin-right: calc(-1 * var(--ot-space-3)); }
/* The share button brings a column's top margin, which dropped it below its neighbour. */
.otr-share .ots-cardshare-open { align-self: center; margin: 0; }
.otr-share { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-frame .otr-league { margin: var(--ot-space-2) 0 0; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); }
.otr-recap .otl-menu h2 { color: var(--ot-text); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); }
@media (min-width: 900px) {
.otr-recap .otl-off-lead .otl-half-team { max-width: none; }
.otr-recap.otl-off .otl-menu ul { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--ot-space-6); }
.ots-frame .otr-recap.otl-off .otl-menu li:nth-last-child(2):nth-child(odd) > * { border-bottom: 0; }
}
.otr-best a { display: inline-flex; align-items: center; min-height: var(--ot-control); }
`;
