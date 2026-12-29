/** Week by week: the race's rows, the lines, and the grid that scrolls inside its card. */
import { CHARTKIT_CSS } from "./chartkit.styles";

export const WEEK_BY_WEEK_CSS = `${CHARTKIT_CSS}
.otl-wbw { min-width: 0; }
/* A laptop has room for the race beside the chart, with the scores under both. */
@media (min-width: 961px) { .otl-wbw-page { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; } .otl-wbw-page > :not(.otl-wbw-half) { grid-column: 1 / -1; } }
.otl-wbw-controls { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); margin-bottom: var(--ot-space-3); }
.otl-wbw-controls input[type="range"] { flex: 1 1 10em; min-width: 0; min-height: 44px; }
.otl-wbw-race { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-1); }
.otl-wbw-race li { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); min-height: 44px; padding: 0 var(--ot-space-2); border-radius: var(--ot-radius-md); background: var(--ot-inset); }
.otl-wbw-race li[data-mine="true"] { outline: 2px solid var(--ot-series-1); outline-offset: -2px; }
.otl-wbw-place { min-width: 1.6em; font-variant-numeric: tabular-nums; font-weight: 650; }
.otl-wbw-name { flex: 1 1 7em; min-width: 0; overflow-wrap: anywhere; }
.otl-wbw-record { margin-left: auto; flex: none; font-variant-numeric: tabular-nums; color: var(--ot-text-2); }
.otl-wbw-line { fill: none; stroke: var(--ot-other); stroke-width: 1.5; stroke-linejoin: round; stroke-linecap: round; }
.otl-wbw-line[data-kind="lead"] { stroke: var(--ot-text-2); stroke-width: 2.25; }
.otl-wbw-line[data-kind="mine"] { stroke: var(--ot-series-1); stroke-width: 3.5; }
.otl-wbw-line[data-kind="picked"] { stroke: var(--ot-series-2); stroke-width: 3; stroke-dasharray: 8 4; }
.otl-wbw-picks { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); margin-top: var(--ot-space-3); }
.otl-wbw-picks button { min-height: 44px; min-width: 0; max-width: 100%; white-space: normal; padding: 0 var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: transparent; color: inherit; font: inherit; font-size: var(--ot-text-sm); cursor: pointer; overflow-wrap: anywhere; }
.otl-wbw-picks button[data-kind="mine"] { border-color: var(--ot-series-1); border-width: 2px; }
.otl-wbw-picks button[aria-pressed="true"] { border-color: var(--ot-series-2); border-width: 2px; border-style: dashed; }
.otl-wbw-scroll { overflow-x: auto; position: relative; }
.otl-wbw-scroll table { border-collapse: separate; border-spacing: 2px; font-size: var(--ot-text-sm); }
.otl-wbw-scroll th[scope="row"] { position: sticky; left: 0; background: var(--ot-surface); min-width: 7em; white-space: normal; overflow-wrap: break-word; line-height: 1.25; text-align: left; vertical-align: middle; padding-right: var(--ot-space-2); z-index: 1; }
.otl-wbw-team { display: flex; align-items: center; gap: var(--ot-space-2); }
@media (max-width: 700px) { .otl-wbw-team > :not(:last-child) { display: none; } }
.otl-wbw-scroll tr[data-mine="true"] th { box-shadow: inset 3px 0 0 var(--ot-series-1); padding-left: var(--ot-space-2); }
.otl-wbw-scroll td button { display: block; width: 100%; min-width: 4.5em; min-height: 44px; border: 0; border-radius: var(--ot-radius-md); color: var(--ot-text); font: inherit; font-variant-numeric: tabular-nums; white-space: nowrap; cursor: pointer; }
.otl-wbw-scroll td button[data-shade="0"] { background: color-mix(in srgb, var(--ot-series-1) 34%, transparent); }
.otl-wbw-scroll td button[data-shade="1"] { background: color-mix(in srgb, var(--ot-series-1) 25%, transparent); }
.otl-wbw-scroll td button[data-shade="2"] { background: color-mix(in srgb, var(--ot-series-1) 17%, transparent); }
.otl-wbw-scroll td button[data-shade="3"] { background: color-mix(in srgb, var(--ot-series-1) 9%, transparent); }
.otl-wbw-scroll td button[data-shade="4"] { background: transparent; }
`;
