/** "Add to calendar" under a draft's date. */
export const CALENDAR_CSS = `
.ot-calendar { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-1) var(--ot-space-3); margin: var(--ot-space-3) 0; }
/* The plain button on every page: the Draft page's card paints its bare buttons amber, and
 * its one amber button is the way into the draft (#2674). */
.ot-calendar .ot-btn { min-height: var(--ot-control); border: 1px solid var(--ot-line-strong); background: var(--ot-btn); color: var(--ot-text); font-size: var(--ot-text-sm); font-weight: 600; }
.ot-calendar span { color: var(--ot-muted); font-size: var(--ot-text-sm); }
`;
