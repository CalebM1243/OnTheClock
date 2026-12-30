/** The NFL teams page's own styles. */
import { CLUB_LINK_CSS } from "../site/ClubLink";
import { CLUB_LOGO_CSS } from "./logo.styles";

export const TEAMS_CSS = `
.ont-divisions { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(280px, 100%), 1fr)); gap: var(--ot-space-3); }
.ont-division h2, .ont-group h2, .ont-games h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-md); }
.ont-division ul, .ont-group ol, .ont-group ul, .ont-games ul { list-style: none; margin: 0; padding: 0; }
.ont-division ul { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(9.5em, 100%), 1fr)); gap: var(--ot-space-1); }
.ont-yours { grid-column: 1 / -1; }
/* "Commanders" beside its picture; no other name is longer. */
@media (min-width: 701px) { .ont-yours ul { grid-template-columns: repeat(auto-fill, minmax(min(11em, 100%), 1fr)); } }
.ont-held { min-height: var(--ot-control); }
.ont-club small.ont-week { min-width: 7ch; min-height: 1.3em; }
.ont-line { display: flex; flex-wrap: wrap; align-items: center; gap: 0 var(--ot-space-1); }
.ont-faces .op-pic { --d: 22px; }
.ont-faces { display: flex; flex-wrap: wrap; align-items: center; gap: 2px; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.ont-club { min-width: 0; display: flex; align-items: center; gap: var(--ot-space-2); min-height: var(--ot-control); padding: var(--ot-space-1) 2px; border-radius: var(--ot-radius-md); color: inherit; text-decoration: none; }
.ont-club:hover { background: var(--ot-bg); }
.ont-club > span:last-child { min-width: 0; overflow-wrap: anywhere; font-weight: 600; }
.ont-club small { display: block; color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 400; }
@media (max-width: 700px) {
  .ont-divisions { gap: var(--ot-space-2); }
  .ont-divisions > .ont-division { margin: 0; padding: var(--ot-space-2); }
  .ont-division h2 { margin: 0 var(--ot-space-1); }
  .ont-division ul { row-gap: 0; }
  .ont-club { padding-block: 0; line-height: 1.25; }
  .ont-club small.ont-city { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
}
${CLUB_LOGO_CSS}
${CLUB_LINK_CSS}
.ont-back { display: inline-flex; align-items: center; min-height: var(--ot-control); color: var(--ot-muted); }
.ont-head { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); padding: var(--ot-space-4); margin-bottom: var(--ot-space-3); border-radius: var(--ot-radius-lg); background: var(--team); color: #ffffff; }
.ont-head h2 { flex: 1; min-width: 0; margin: 0; font-size: var(--ot-text-lg); }
.ont-head h2 small { display: block; font-size: var(--ot-text-sm); font-weight: 400; }
.ont-head p { margin: 0; font-size: var(--ot-text-sm); }
.ont-head .ont-logo { width: 56px; height: 56px; background: #ffffff; color: #1a1210; }
.ont-head .ont-logo img { width: 44px; height: 44px; }
.ont-games li { display: grid; grid-template-columns: 5.5em 4.5em 1fr; gap: var(--ot-space-2); padding: var(--ot-space-1) 0; }
.ont-full { display: inline-flex; align-items: center; min-height: var(--ot-control); }
.ont-given h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-md); }
.ont-given ul { list-style: none; margin: 0; padding: 0; }
.ont-given li { display: flex; flex-wrap: wrap; justify-content: space-between; gap: var(--ot-space-1) var(--ot-space-2); padding: var(--ot-space-1) 0; }
.ont-row { display: flex; align-items: center; gap: var(--ot-space-2); min-height: var(--ot-control); padding: var(--ot-space-1) 0; }
.ont-place { flex: none; width: 1.5em; color: var(--ot-muted); text-align: right; }
.ont-who { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.ont-marks { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-1); }
.ont-marks:empty { display: none; }
.ont-part { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ont-next-up { padding: 0 var(--ot-space-2); border-radius: var(--ot-radius-md); background: var(--ot-good-bg); color: var(--ot-text); font-size: var(--ot-text-xs); font-weight: 700; }
.ont-owner { flex: none; max-width: 38%; color: var(--ot-muted); font-size: var(--ot-text-sm); text-align: right; overflow-wrap: anywhere; }
.ont-owner[data-mine="true"] { color: var(--ot-text); font-weight: 700; }
.ont-read { margin: var(--ot-space-2) 0; }
.ont-views { display: flex; gap: var(--ot-space-4); margin-bottom: var(--ot-space-3); }
.ont-views a { display: inline-flex; align-items: center; min-height: var(--ot-control); color: var(--ot-muted); font-weight: 600; }
.ont-views a[aria-current="page"] { color: var(--ot-text); border-bottom: 3px solid var(--ot-accent-mark); }
.ont-off h2, .ont-free h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-md); }
.ont-off h3 { margin: var(--ot-space-3) 0 var(--ot-space-1); font-size: var(--ot-text-base); }
.ont-off ul { list-style: none; margin: 0; padding: 0; }
.ont-off summary { min-height: var(--ot-control); display: flex; align-items: center; cursor: pointer; font-weight: 600; }
.ont-free-words { margin: 0 0 var(--ot-space-2); font-weight: 700; }
.ont-free-bar { height: 10px; border-radius: var(--ot-radius-sm); background: var(--ot-inset); overflow: hidden; }
.ont-free-bar span { display: block; height: 100%; background: var(--ot-accent-mark); }
.ont-moves { display: grid; gap: var(--ot-space-3); }
.ont-other { display: inline-flex; align-items: center; justify-content: flex-end; gap: var(--ot-space-1); }
.ont-other .ont-logo { width: 28px; height: 28px; }
.ont-other .ont-logo img { width: 22px; height: 22px; }
.ont-free table { width: 100%; border-collapse: collapse; margin-top: var(--ot-space-3); }
.ont-free th, .ont-free td { vertical-align: middle; padding: var(--ot-space-1); border-bottom: 1px solid var(--ot-line); text-align: right; }
.ont-free th:first-child { text-align: left; }
.ont-free tbody th { font-weight: 400; }
@media (min-width: 900px) { .ont-moves { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-4); } }
`;
