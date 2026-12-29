/** The waiver results' own styles (the cards, faces and names come from the shared ones). */
export const CLAIMS_CSS = `
.otcn-weeks { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); margin-top: var(--ot-space-3); }
.otcn-weeks button { flex: 1 0 auto; max-width: 14em; }
.otcn-top { margin: var(--ot-space-3) 0 0; display: grid; gap: var(--ot-space-3); }
.otcn-top dt { color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; }
.otcn-top dd { margin: 0; overflow-wrap: anywhere; }
.otcn-others { margin: var(--ot-space-1) 0 0; padding: 0; list-style: none; font-size: var(--ot-text-sm); color: var(--ot-text-2); overflow-wrap: anywhere; }
.otcn-near { font-size: var(--ot-text-sm); color: var(--ot-accent-text); font-weight: 600; }
.otcn-money { margin: var(--ot-space-2) 0 0; padding: 0; list-style: none; font-size: var(--ot-text-sm); }
.otcn-money li { display: flex; justify-content: space-between; gap: var(--ot-space-3); padding: var(--ot-space-1) 0; }
.otcn-money li span { min-width: 0; overflow-wrap: anywhere; }
.otcn-money li b { flex: none; font-variant-numeric: tabular-nums; }
.otcn-money [data-mine] { color: var(--ot-accent-text); }
.otcn-money summary { min-height: 44px; }
.otcn .otl-avatar { align-self: flex-start; }
@media (min-width: 900px) { .otl-page.otcn[data-cols] > .otcn-wide { grid-column: 1 / -1; } }
@media (min-width: 900px) { .otcn-weeks { justify-content: flex-start; } .otcn-weeks .ot-btn { flex: 0 0 auto; } }
`;
