/** The record book's own styles (the rows and cards come from the shared ones). */
export const RECORDS_CSS = `
.otlr-big { margin: 0; font-size: var(--ot-text-title); font-weight: 700; font-family: var(--ot-font-head); font-variant-numeric: tabular-nums; line-height: 1.15; }
.otlr-who { margin: var(--ot-space-1) 0 0; font-weight: 600; overflow-wrap: anywhere; }
.otlr-when { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otlr-next { margin: var(--ot-space-3) 0 0; padding: 0; list-style: none; font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.otlr-next li { margin: 0 0 var(--ot-space-1); overflow-wrap: anywhere; }
.otlr-yours { margin: var(--ot-space-2) 0 var(--ot-space-2); font-size: var(--ot-text-sm); color: var(--ot-accent-text); overflow-wrap: anywhere; }
.otlr .ots-card > h2 + p { margin-top: 0; }
@media (min-width: 900px) { .otl-page.otlr[data-cols] > .otlr-wide { grid-column: 1 / -1; } }
`;
