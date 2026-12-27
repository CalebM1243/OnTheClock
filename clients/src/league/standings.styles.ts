/** The Standings page's styles. */
export const STANDINGS_CSS = `
.otl-stand-place { display: flex; align-items: baseline; gap: var(--ot-space-2); margin: 0; }
.otl-stand-place strong { font-family: var(--ot-font-head); font-size: var(--ot-text-giant); font-weight: 700; line-height: 1; font-variant-numeric: tabular-nums; }
.otl-stand-place span { color: var(--ot-text-2); }
.otl-stand-you .otl-team-sub { margin: var(--ot-space-1) 0 0; }
/* Under the last playoff place. */
.otl-stand > li[data-cut="true"] { box-shadow: 0 2px 0 var(--ot-accent-mark); }
.otl-stand-pts { display: flex; flex-wrap: wrap; gap: 0 .7em; font-variant-numeric: tabular-nums; }
.otl-stand-pts span { white-space: nowrap; }
.otl-stand .otl-meter { max-width: 14rem; }
`;
