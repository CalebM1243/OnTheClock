/** The best-of-the-week page's own styles. */
export const LEADERS_CSS = `
.onl-weeks { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); margin-bottom: var(--ot-space-3); }
.onl-weeks h2 { flex: 1 1 100%; margin: 0; font-size: var(--ot-text-lg); }
.onl-weeks .ots-cardshare-open { margin: 0; }
.onl-card { margin: 0 0 var(--ot-space-3); }
.onl-card h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-md); }
.onl-list { list-style: none; margin: 0; padding: 0; }
.onl-row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); min-height: var(--ot-control); padding: var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); }
.onl-lead { flex: none; width: 2.6em; font-size: var(--ot-text-xs); font-weight: 700; color: var(--ot-muted); }
.onl-who { flex: 1 1 8em; min-width: 0; overflow-wrap: anywhere; }
.onl-who small, .onl-end small { display: block; font-size: var(--ot-text-xs); color: var(--ot-muted); }
.onl-end { flex: none; max-width: 100%; margin-left: auto; text-align: right; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.onl-holder[data-status="yours"] { color: var(--ot-text); font-weight: 700; }
.onl-total { display: flex; justify-content: space-between; margin: var(--ot-space-2) 0 0; font-size: var(--ot-text-lg); }
.onl-said { margin: var(--ot-space-2) 0 0; }
`;
