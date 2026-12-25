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
.otr-recap .otl-note { color: var(--ot-muted); font-size: var(--ot-text-sm); margin: 0; }
.otr-share { display: flex; align-items: center; gap: var(--ot-space-3); color: var(--ot-muted); font-size: var(--ot-text-sm); }
`;
