import { WIDE_FROM } from "../site/wide";

/** The record page's own styles, over the shared site look. */
export const RECORD_CSS = `
.otrc-page, .otrc-weeks { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
/* On a laptop the pickups stand beside the lineup weeks. */
@media ${WIDE_FROM} {
  .otrc-page:has(> .otrc-weeks):has(> .otrc-pickups) { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: var(--ot-space-4); align-items: start; }
  .otrc-page:has(> .otrc-weeks) > .otrc-lead { grid-column: 1 / -1; }
}
.otrc-total { margin: 0; font: 700 var(--ot-text-xl)/1.2 var(--ot-font-head); text-wrap: balance; }
.otrc-note { margin: var(--ot-space-1) 0 0; color: var(--ot-text-2); }
.otrc-week h2 { margin: 0 0 var(--ot-space-2); font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.otrc-swaps { list-style: none; margin: 0; padding: 0; }
.otrc-swaps li { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: var(--ot-space-1) var(--ot-space-3); padding: var(--ot-space-3) 0; border-top: 1px solid var(--ot-line); overflow-wrap: anywhere; }
.otrc-made { grid-column: 1; margin: 0; color: var(--ot-text-2); }
.otrc-line { margin: 0; }
.otrc-verdict { grid-column: 2; grid-row: 1; font-weight: 700; white-space: nowrap; }
`;
