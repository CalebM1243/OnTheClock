/** The styles of both lineups side by side, fetched with the page (Versus.tsx). */
import { BOTH_MEETS_CSS, MEETS_CSS } from "./meets.styles";
export const BOTH_CSS = `${MEETS_CSS}${BOTH_MEETS_CSS}
.otvs-page { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
.otvs-card { container-type: inline-size; }
.otvs-steps { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-2); }
.ots-frame .otvs-step { display: inline-flex; align-items: center; gap: var(--ot-space-1); min-height: 44px; }
/* A quiet pager, as in the player view: the game comes first. */
:is(#app, .ots-frame) .otvs-step { border-color: transparent; background: transparent; box-shadow: none; color: var(--ot-link); }
.ots-frame .otvs-step[aria-disabled="true"] { opacity: 0.45; cursor: default; }
.otvs-at { color: var(--ot-muted); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.ots-frame .otvs-home { flex: 1 0 100%; min-height: 44px; }
.otvs-rival { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otvs-rival > .otl-note { margin: 0; }
.otvs-card > .otl-note { margin: 0 0 var(--ot-space-3); }
.ots-frame .otvs-link { min-height: 44px; margin-block: -12px; padding: 0; border: 0; background: none; box-shadow: none; color: var(--ot-link); font: inherit; text-decoration: underline; text-underline-offset: 3px; cursor: pointer; }
.ots-card .otvs-table { --pic: 36px; display: table; width: 100%; max-width: 920px; margin: 0 auto; table-layout: fixed; border-collapse: collapse; }
.otvs-table .op-pic { --d: var(--pic); }
.ots-card .otvs-table :is(th, td) { padding: 0; vertical-align: middle; }
.otvs-table :is(th, td):nth-child(2) { width: max(48px, 3 * var(--ot-text-xs)); }
.otvs-table thead th > :first-child:not(:only-child) { margin-right: var(--ot-space-2); }
.otvs-table thead th { white-space: normal; overflow-wrap: anywhere; padding-bottom: var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; text-align: left; text-transform: none; letter-spacing: 0; }
.ots-card .otvs-table :is(th, td):last-child { text-align: right; }
.ots-card .otvs-table tbody tr:last-child > * { border-bottom: 0; }
.ots-card .otvs-table tr.otvs-group th { width: auto; padding: var(--ot-space-3) 0 var(--ot-space-1); text-align: left; font-size: var(--ot-text-sm); font-weight: 700; color: var(--ot-text-2); text-transform: none; letter-spacing: 0; border-bottom: 1px solid var(--ot-line); }
.otvs-table .otvs-slot { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 700; text-align: center; }
.otvs-man { box-sizing: border-box; min-height: 64px; white-space: normal; padding: var(--ot-space-2) 4px var(--ot-space-2) 0; display: grid; grid-template-columns: var(--pic) minmax(0, 1fr); column-gap: var(--ot-space-2); align-content: center; align-items: center; }
.otvs-man > :is(.op-lead, .ot-tap) { grid-row: 1 / 3; margin: 0; }
.otvs-name { min-width: 0; font-size: var(--ot-text-sm); font-weight: 650; line-height: 1.25; overflow-wrap: anywhere; }
.otvs-line { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 6px; min-width: 0; }
/* What he has done in his game: a row of its own under his points, beside his picture's column. */
.otvs-did { grid-column: 2; min-width: 0; color: var(--ot-text-2); font-size: var(--ot-text-xs); line-height: 1.3; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
td:last-child > .otvs-man > .otvs-did { grid-row: 3; }
.otvs-pts { font-family: var(--ot-font-head); font-size: var(--ot-text-xl); font-weight: 700; line-height: 1.1; font-variant-numeric: tabular-nums; }
.otvs-score { display: flex; align-items: baseline; gap: 4px; white-space: nowrap; }
.otvs-off { color: var(--ot-bad); font-size: var(--ot-text-xs); font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap; }
.otvs-off[data-up="true"] { color: var(--ot-good); }
.ots-card .otvs-stood { width: 100%; max-width: 920px; margin-inline: auto; }
.otvs-stood-one { display: inline-block; }
.otvs-stood-who { display: inline-block; max-width: 100%; overflow-wrap: anywhere; }
.otvs-man[data-lower="true"] .otvs-pts { color: var(--ot-muted); font-weight: 600; }
.otvs-meta { color: var(--ot-muted); font-size: var(--ot-text-xs); white-space: nowrap; }
.otvs-more { display: none; }
@container (max-width: 42.6em) { .otvs-full { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; } }
.otvs-man[data-empty] { grid-template-columns: minmax(0, 1fr); }
.otvs-man[data-empty] .otvs-name { color: var(--ot-muted); }
td:last-child > .otvs-man { grid-template-columns: minmax(0, 1fr) var(--pic); }
td:last-child > .otvs-man > :is(.op-lead, .ot-tap) { grid-column: 2; }
td:last-child > .otvs-man > :not(.op-lead, .ot-tap) { grid-column: 1; }
td:last-child > .otvs-man > .otvs-name { grid-row: 1; }
td:last-child > .otvs-man > .otvs-line { grid-row: 2; flex-direction: row-reverse; }
td:last-child > .otvs-man[data-empty] { grid-template-columns: minmax(0, 1fr); }
/* On a phone what he stands above or below wraps under the score instead of running into it. */
@container (max-width: 42.64em) { .otvs-line { flex-wrap: wrap; column-gap: 6px; row-gap: 0; } .otvs-score { flex-wrap: wrap; column-gap: 4px; row-gap: 0; } td:last-child .otvs-score { justify-content: flex-end; } }
/* The narrowest phones: room for a "Questionable" tag between the picture and the slot. */
@container (max-width: 17em) { .otvs-meta { white-space: normal; } }
@container (max-width: 300px) { .ots-card .otvs-table { --pic: 24px; } .otvs-table :is(th, td):nth-child(2) { width: max(36px, 2.8 * var(--ot-text-xs)); } .otvs-man, td:last-child > .otvs-man { column-gap: 4px; padding-right: 0; } .otvs-pts { font-size: var(--ot-text-lg); } .otvs-name .op-injury { padding-inline: 2px; font-size: var(--ot-text-xs); } }
/* Large text: the picture stands over the name. */
@container (max-width: 14em) {
  .otvs-man:not([data-empty]), td:last-child > .otvs-man:not([data-empty]) { grid-template-columns: minmax(0, 1fr); }
  .otvs-man > :is(.op-lead, .ot-tap), td:last-child > .otvs-man > :is(.op-lead, .ot-tap) { grid-area: 1 / 1; }
  td:last-child > .otvs-man > :is(.op-lead, .ot-tap) { justify-self: end; }
  .otvs-man > .otvs-name, td:last-child > .otvs-man > .otvs-name { grid-row: 2; }
  .otvs-man > .otvs-line, td:last-child > .otvs-man > .otvs-line { grid-row: 3; }
  .otvs-man > .otvs-did, td:last-child > .otvs-man > .otvs-did { grid-column: 1; grid-row: 4; }
  .otvs-name .op-injury { padding-inline: 2px; font-size: min(var(--ot-text-xs), 5cqi); }
  .otvs-meta { white-space: normal; }
}
/* Room for the whole line: the points stand by the slot, his club and game under his name. */
@container (min-width: 42.65em) {
  .ots-card .otvs-table { --pic: 44px; }
  .otvs-table :is(th, td):nth-child(2) { width: 96px; }
  .otvs-more { display: inline; }
  .otvs-short { display: none; }
  .otvs-meta > span + span:not(.otvs-club)::before { content: "· "; }
  .otvs-name { font-size: var(--ot-text-md); }
  .otvs-line { display: contents; }
  .otvs-man, td:last-child > .otvs-man { column-gap: var(--ot-space-3); }
  .otvs-man:not([data-empty]) { grid-template-columns: var(--pic) minmax(0, 1fr) auto; }
  .otvs-score { grid-column: 3; grid-row: 1 / 3; flex-direction: column; align-items: flex-end; gap: 0; }
  .otvs-pts { font-size: var(--ot-text-title); }
  .otvs-meta { grid-column: 2; grid-row: 2; font-size: var(--ot-text-sm); }
  .otvs-did { grid-row: 3; font-size: var(--ot-text-sm); }
  td:last-child > .otvs-man:not([data-empty]) > .otvs-did { grid-column: 2; }
  td:last-child > .otvs-man:not([data-empty]) { grid-template-columns: auto minmax(0, 1fr) var(--pic); }
  td:last-child > .otvs-man > :is(.op-lead, .ot-tap) { grid-column: 3; }
  td:last-child > .otvs-man:not([data-empty]) > .otvs-name { grid-column: 2; }
  td:last-child .otvs-score { grid-column: 1; align-items: flex-start; }
}
`;
