import { SCRUB_CSS } from "./chart-scrub.styles";

export const CHARTKIT_CSS = `${SCRUB_CSS}
.otc-chartbox { width: 100%; }
.otc-chartbox svg { display: block; max-width: 100%; height: auto; }
.otc-legend { list-style: none; margin: 10px 0 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px 18px; }
.otc-legend li { display: flex; align-items: center; gap: 6px; font-size: var(--ot-text-sm); color: var(--ot-text-2); min-width: 0; }
.otc-swatch { width: 14px; height: 4px; border-radius: 2px; flex: none; }
.otc-legend-name { overflow-wrap: anywhere; }
.otc-legend-val { color: var(--ot-text); font-variant-numeric: tabular-nums; font-weight: 600; }
.otc-grid { stroke: var(--ot-line); stroke-width: 1; }
.otc-zero { stroke: var(--ot-axis); stroke-width: 1; }
@media (forced-colors: active) { .ots-frame .otc-tick { fill: CanvasText; } }
.otc-tick { fill: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
`;
