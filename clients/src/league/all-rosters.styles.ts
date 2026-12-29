import { UPRIGHT } from "../ui/SiteNav";
/** All rosters: columns side by side; on a phone one a screen with the next at the edge.
 * A column is only drawn as it comes near (a dynasty league holds some 400 faces). */
export const ALL_ROSTERS_CSS = `
.otl-rosters { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
.otl-ros-jump { display: flex; flex-wrap: wrap; gap: var(--ot-space-1); }
.otl-ros-jump button { display: inline-flex; align-items: center; justify-content: center; min-width: 44px; min-height: 44px; padding: 0; border: 0; border-radius: var(--ot-radius-md); background: transparent; cursor: pointer; }
.otl-ros-cols { display: grid; grid-auto-flow: column; grid-auto-columns: max(85%, min(100%, 16em)); gap: var(--ot-space-3); overflow-x: auto; scroll-snap-type: x mandatory; padding-bottom: var(--ot-space-2); }
@media (min-width: 701px) { .otl-ros-cols { grid-auto-flow: row; grid-template-columns: repeat(auto-fill, minmax(min(208px, 100%), 1fr)); overflow-x: visible; scroll-snap-type: none; } .otl-ros-jump { display: none; } }
.otl-ros-team { scroll-snap-align: start; min-width: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); padding: var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); content-visibility: auto; contain-intrinsic-size: auto 600px; }
.otl-ros-team[data-mine="true"] { border-color: var(--ot-line-strong); background: var(--ot-inset); }
.otl-ros-team header { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); }
.otl-ros-team h3 { margin: 0; min-width: 0; flex: 1 1 6em; font-size: var(--ot-text-md); overflow-wrap: anywhere; }
.otl-ros-record { font-variant-numeric: tabular-nums; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otl-ros-team h4 { margin: 0 0 var(--ot-space-1); font-size: var(--ot-text-xs); color: var(--ot-muted); text-transform: uppercase; }
.otl-ros-team ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-1); }
.otl-ros-team li { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); min-height: 44px; }
.otl-ros-who { flex: 1 1 5em; min-width: 0; display: flex; flex-direction: column; overflow-wrap: anywhere; font-size: var(--ot-text-sm); }
.otl-ros-team .ot-btn { margin-top: auto; white-space: normal; max-width: 100%; height: auto; }
.otl-ros-points { margin-left: auto; flex: none; font-variant-numeric: tabular-nums; font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.otl-ros-ir { border-top: 1px solid var(--ot-line); padding-top: var(--ot-space-2); }
/* The seven positions on one line, joined up as Waivers has them: not five and two. With
   large text they still wrap rather than shrink. */
@media ${UPRIGHT} {
  .otl-rosters .otl-ros-one { gap: 2px; padding: 3px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); }
  .otl-rosters .otl-ros-one button { flex: 1 0 auto; min-width: 32px; padding: 0 var(--ot-space-1); border-color: transparent; border-radius: var(--ot-radius-sm); }
  .otl-rosters .otl-ros-one button[aria-pressed="true"] { border-color: var(--ot-text); }
}
`;
