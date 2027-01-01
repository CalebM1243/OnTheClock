import { NARROW_CSS } from "../site/narrow.styles";

/** The schedule page's own styles. Shading marks this week and byes, never how hard a game
 * is. */
import { CLUB_LINK_CSS } from "../site/ClubLink";

export const SCHEDULE_CSS = `${CLUB_LINK_CSS}${NARROW_CSS}
.ons-year { margin: var(--ot-space-3) 0 var(--ot-space-2); font-size: var(--ot-text-lg); }
.ons-choices { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); margin-bottom: var(--ot-space-3); }
.ons-choice { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); font-size: var(--ot-text-sm); color: var(--ot-muted); }
@media (max-width: 700px) { .ons-choices { flex-wrap: nowrap; overflow-x: auto; } .ons-choice { flex: none; flex-wrap: nowrap; } }
.ons-scroll { position: relative; max-width: 100%; max-height: 75vh; overflow: auto; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); }
.ons-grid { border-collapse: separate; border-spacing: 0; font-size: var(--ot-text-sm); }
.ons-grid th, .ons-grid td { padding: var(--ot-space-1) var(--ot-space-2); border-bottom: 1px solid var(--ot-line); white-space: nowrap; text-align: center; vertical-align: middle; }
.ons-grid thead th, .ons-grid thead td { position: sticky; top: 0; z-index: 2; background: var(--ot-raised); }
.ons-grid thead tr.ons-groups + tr th { top: 2em; }
.ons-grid tr.ons-groups th, .ons-grid tr.ons-groups td { height: 2em; box-sizing: border-box; font-size: var(--ot-text-xs); }
.ons-grid thead tr th:first-child, .ons-grid thead tr td:first-child { left: 0; z-index: 3; }
.ons-grid tbody th { position: sticky; left: 0; z-index: 1; background: var(--ot-raised); text-align: left; font-weight: 700; }
.ons-grid tbody th a { display: inline-flex; align-items: center; gap: var(--ot-space-2); min-height: var(--ot-control); color: inherit; text-decoration: none; }
.ons-grid tbody th .ont-logo { width: 24px; height: 24px; }
.ons-grid tbody th .ont-logo img { width: 18px; height: 18px; }
.ons-mine { display: block; max-width: 16em; white-space: normal; font-size: var(--ot-text-xs); font-weight: 400; color: var(--ot-muted); }
.ons-grid [data-now="true"], .ons-weeks li[data-now="true"] { background: var(--ot-inset); box-shadow: inset 0 3px 0 var(--ot-text); }
.ons-grid td[data-bye="true"], .ons-weeks li[data-bye="true"] { font-style: italic; color: var(--ot-muted); }
.ons-card { margin: 0 0 var(--ot-space-3); }
.ons-card h2 { display: flex; align-items: center; gap: var(--ot-space-2); margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-md); }
.ons-card h2 .ot-club { gap: var(--ot-space-2); color: inherit; }
.ons-weeks, .ons-weeks ul { list-style: none; margin: 0; padding: 0; }
.ons-weeks > li { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: var(--ot-space-1) var(--ot-space-2); padding: var(--ot-space-2); border-bottom: 1px solid var(--ot-line); }
.ons-weeks li small { grid-column: 1 / -1; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.ons-weeks > li.ons-off { grid-template-columns: minmax(0, 1fr); }
.ons-weeks li a, .ons-more { display: inline-flex; align-items: center; min-height: var(--ot-control); }
`;
