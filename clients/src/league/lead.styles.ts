import { WIDE_FROM } from "../site/wide";

export const LEAD_CSS = `
.otw-lead { container-type: inline-size; }
.otw-score, .otw-best { display: grid; grid-template-columns: 1fr 1fr; column-gap: var(--ot-space-3); min-width: 0; }
.otw-side { display: grid; grid-template-columns: auto minmax(0, 1fr); grid-template-rows: 1fr auto; align-items: center; gap: var(--ot-space-3) var(--ot-space-2); min-width: 0; }
.otw-side .otl-team-name { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; white-space: normal; overflow-wrap: anywhere; text-wrap: balance; line-height: 1.2; }
.otw-pts { grid-column: 1 / -1; font-family: var(--ot-font-head); font-size: min(var(--ot-text-big), 18vw); font-weight: 700; line-height: .9; font-variant-numeric: tabular-nums; }
.otw-side[data-lost="true"] :is(.otw-pts, .otl-team-name) { color: var(--ot-muted); }
.otw-best { list-style: none; margin: 0; padding: var(--ot-space-3) 0 0; border-top: 1px solid var(--ot-line); }
.otw-best > li { display: flex; align-items: center; min-width: 0; }
.otw-man { min-width: 0; line-height: 1.25; overflow-wrap: anywhere; }
.otw-man strong { display: block; font-size: var(--ot-text-sm); }
/* The right side mirrors the left, so the two scores stand at the card's edges. */
.otw-side:last-child { grid-template-columns: minmax(0, 1fr) auto; text-align: right; justify-items: end; }
.otw-side:last-child > :is(.ots-team, button) { grid-area: 1 / 2; }
.otw-side:last-child .otl-team-name { grid-area: 1 / 1; }
.otw-best > li:last-child { flex-direction: row-reverse; text-align: right; }
.otw-best > li:last-child .op-lead { margin: 0 0 0 10px; }
/* Large text on a phone: the name under the disc, and the two starters under each other. */
@container (max-width: 12em) {
  .otw-side, .otw-side:last-child { grid-template-columns: minmax(0, 1fr); }
  .otw-side:last-child > :is(.ots-team, button, .otl-team-name) { grid-area: auto; }
  .otw-side .otl-team-name { -webkit-line-clamp: 3; }
  .otw-best { grid-template-columns: minmax(0, 1fr); row-gap: var(--ot-space-3); }
}
@media (max-width: 379px) { .otw-pts { font-size: min(var(--ot-text-display), 18vw); } }
@media (max-width: 339px) { .otw-pts { font-size: min(var(--ot-text-title), 15vw); } }
@media ${WIDE_FROM} { .otw-pts { font-size: min(var(--ot-text-giant), 20cqi); } .otw-side .otl-team-name { font-size: var(--ot-text-md); } }
`;
