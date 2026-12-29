/** What the League pages behind More share: rows of teams, big figures, the lead card, the
 * thin bar, two halves side by side, and the fold with the explanation. */
import { TEAM_DISC_CSS } from "../site/TeamDisc";

export const TEAM_CSS = `${TEAM_DISC_CSS}
.otl-page { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
.otl-page h2 { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
@media (min-width: 900px) {
  .otl-page[data-cols] { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: var(--ot-space-4); align-items: start; }
  .otl-page[data-cols] > .otl-wide { grid-column: 1 / -1; }
}
.otl-col { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
@media (min-width: 900px) { .otl-col { gap: var(--ot-space-4); } }
.otl-twocols { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
@media (min-width: 900px) { .otl-page[data-cols] > .otl-twocols { grid-column: 1 / -1; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-4); align-items: start; } }
.otl-headline { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-2) var(--ot-space-3); margin-bottom: var(--ot-space-3); }
:is(.ots-card, .otl-page) .otl-headline h2 { margin: 0; }
:is(.otl-teams, .otl-tiles) { container-type: inline-size; }
.otl-teams { list-style: none; margin: 0; padding: 0; }
.otl-teams > li { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 60px; padding: 10px 0; box-sizing: border-box; min-width: 0; }
.otl-teams > li + li { border-top: 1px solid var(--ot-line); }
.otl-teams > li:first-child { padding-top: 0; }
.otl-teams:last-child > li:last-child { padding-bottom: 0; }
.ots-frame .otl-foldcard > summary { color: var(--ot-text); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.otl-foldcard > .otl-teams { margin-top: var(--ot-space-3); }
.otl-place { flex: none; width: max(24px, 1.1 * var(--ot-text-lg)); display: flex; flex-direction: column; align-items: center; gap: 2px; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); line-height: 1.1; font-weight: 700; color: var(--ot-text-2); font-variant-numeric: tabular-nums; }
@media (max-width: 360px) { .otl-page .ots-team-l { --d: 48px; } }
.otl-team-words { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.otl-team-name { font-weight: 650; line-height: 1.25; color: var(--ot-text); overflow-wrap: anywhere; }
.otl-team-sub { color: var(--ot-muted); font-size: var(--ot-text-sm); line-height: 1.35; overflow-wrap: anywhere; }
/* On its own as a paragraph it is a sentence to read, not the line under a name. */
:where(p).otl-team-sub { font-size: var(--ot-text-base); }
.otl-team-right { flex: none; display: flex; flex-direction: column; align-items: flex-end; gap: var(--ot-space-1); text-align: right; }
.otl-fig { flex: none; display: inline-flex; flex-direction: column; gap: 1px; text-align: right; }
.otl-fig-num { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); line-height: 1.1; font-weight: 700; color: var(--ot-text); white-space: nowrap; font-variant-numeric: tabular-nums; }
.otl-fig[data-tone="up"] .otl-fig-num { color: var(--ot-good); }
.otl-fig[data-tone="down"] .otl-fig-num { color: var(--ot-bad); }
.otl-fig[data-tone="none"] .otl-fig-num { color: var(--ot-muted); }
.otl-fig-under { color: var(--ot-muted); font-size: var(--ot-text-xs); line-height: 1.3; }
.otl-meter { display: block; height: 6px; margin-top: var(--ot-space-1); border-radius: var(--ot-radius-sm); background: var(--ot-raised); overflow: hidden; }
.otl-meter > span { display: block; height: 100%; min-width: 2px; border-radius: var(--ot-radius-sm); background: var(--ot-other); }
.otl-meter[data-mine] > span { background: var(--ot-meter); }
@media (forced-colors: active) { .otl-meter { border: 1px solid CanvasText; } .otl-meter > span { forced-color-adjust: none; } }
.otl-halves { display: grid; gap: var(--ot-space-3); margin: 0; padding: 0; list-style: none; }
.otl-half-team { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); min-width: 0; }
.otl-half-team > .otl-team-words { flex-basis: min(60%, calc((var(--ot-u) - 1px) * 600)); }
.otl-half-team > .otl-fig { margin-left: auto; }
.otl-half-team .otl-fig-num { font-size: var(--ot-text-title); }
.otl-half-team .otl-team-name { font-size: var(--ot-text-md); }
.otl-show-all { margin-top: var(--ot-space-3); }
/* The page of all leagues: here, not with its own styles, because its title stands while they load. */
.ola { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
.otl-whole { white-space: nowrap; }
@container (max-width: 14em) { .otl-whole { white-space: normal; } }
.otl-kicker { color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-halves > * + * { border-top: 1px solid var(--ot-line); padding-top: var(--ot-space-3); }
@media (min-width: 700px) {
  .otl-halves { grid-template-columns: 1fr 1fr; gap: var(--ot-space-5); }
  .otl-halves > * + * { border-top: 0; padding-top: 0; border-left: 1px solid var(--ot-line); padding-left: var(--ot-space-5); }
}
.otl-cell-team > .ots-team + span { min-width: 5em; white-space: normal; overflow-wrap: anywhere; }
@media (max-width: 700px) { .otl-cell-team > .ots-team + span { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; min-width: 6.5em; } }
.otl-cell-team { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; font-weight: 600; }
/* Large text on a phone: the name has the line, the figure stands under it. */
@container (max-width: 17em) {
  :is(.otl-teams, .otl-tiles) > li { flex-wrap: wrap; }
  :is(.otl-teams, .otl-tiles) > li > .otl-team-words { flex-basis: calc(100% - 110px); }
  :is(.otl-teams, .otl-tiles) > li > :is(.otl-team-right, .otl-fig) { margin-left: auto; }
}
.otl-sr { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
`;
