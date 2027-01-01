import { NARROW_CSS } from "../site/narrow.styles";

/** The best-of-the-week page's own styles. */
export const LEADERS_CSS = `${NARROW_CSS}
.onl-weeks { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); margin-bottom: var(--ot-space-3); }
.onl-weeks h2 { flex: 1 1 auto; margin: 0; font-size: var(--ot-text-md); text-align: center; }
.onl-weeks .ot-btn { display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-width: var(--ot-control); text-decoration: none; }
.onl-step { flex: none; min-width: var(--ot-control); }
.onl-weeks .ots-cardshare-open { margin: 0; }
.onl-card { margin: 0 0 var(--ot-space-3); }
.onl-card h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-md); }
.onl-list { list-style: none; margin: 0; padding: 0; }
.onl-row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); min-height: var(--ot-control); padding: var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); }
.onl-face { display: contents; }
.onl-lead { flex: none; width: 2.6em; font-size: var(--ot-text-xs); font-weight: 700; color: var(--ot-muted); }
.onl-who { flex: 1 1 8em; min-width: 0; overflow-wrap: anywhere; }
.onl-under { display: flex; gap: 6px; min-width: 0; }
.onl-under > :first-child { flex: none; }
@media (max-width: 17em) { .onl-under { flex-wrap: wrap; } }
.onl-who small { display: block; font-size: var(--ot-text-xs); color: var(--ot-muted); }
.onl-end { flex: none; margin-left: auto; font-variant-numeric: tabular-nums; }
.onl-holder[data-status="yours"] { color: var(--ot-text); font-weight: 700; }
.onl-total { max-width: none; display: flex; justify-content: space-between; margin: var(--ot-space-2) 0 0; font-size: var(--ot-text-lg); }
.onl-said { margin: var(--ot-space-2) 0 0; }
@media (max-width: 400px) {
  .onl-face { display: flex; flex: none; flex-direction: column-reverse; align-items: center; }
  .onl-lead { width: auto; }
  .onl-who { font-size: var(--ot-text-sm); }
}
`;
