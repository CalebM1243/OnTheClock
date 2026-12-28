export const SCRUB_CSS = `
.otl-scrub { position: relative; touch-action: pan-y; -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; cursor: crosshair; border-radius: var(--ot-radius-md); }
.otl-scrub:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.otl-scrub-marks line { stroke: var(--ot-text-2); stroke-width: 1; stroke-dasharray: 3 3; }
.otl-scrub-marks circle { fill: var(--ot-text-2); stroke: var(--ot-surface); stroke-width: 1.5; }
.otl-scrub-marks circle[data-kind="mine"] { fill: var(--ot-series-1); stroke-width: 2.5; }
.otl-scrub-marks circle[data-kind="picked"] { fill: var(--ot-series-2); stroke-width: 2.5; }
.otl-scrub-card { position: absolute; top: 0; z-index: 1; display: grid; gap: 2px; min-width: 132px; max-width: 60%; padding: var(--ot-space-2) var(--ot-space-3); box-sizing: border-box; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: var(--ot-raised); box-shadow: 0 8px 24px rgb(0 0 0 / 0.3); font-size: var(--ot-text-sm); color: var(--ot-text-2); pointer-events: none; }
.otl-scrub-card b { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 600; }
.otl-scrub-card span { display: flex; justify-content: space-between; gap: var(--ot-space-3); }
.otl-scrub-card i { font-style: normal; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otl-scrub-card em { white-space: nowrap; font-style: normal; font-weight: 700; color: var(--ot-text); font-variant-numeric: tabular-nums; }
.otl-scrub-card span[data-kind="mine"] i { color: var(--ot-accent-mark); font-weight: 700; }
.otl-scrub-card span[data-kind="picked"] i { color: var(--ot-link); font-weight: 650; }
@supports ((-webkit-backdrop-filter: blur(1px)) or (backdrop-filter: blur(1px))) {
  .otl-scrub-card { background: color-mix(in srgb, var(--ot-raised) 78%, transparent); -webkit-backdrop-filter: blur(14px) saturate(1.5); backdrop-filter: blur(14px) saturate(1.5); }
}
@media (prefers-reduced-transparency: reduce), (forced-colors: active) { .otl-scrub-card { background: var(--ot-raised); -webkit-backdrop-filter: none; backdrop-filter: none; } }
@media (forced-colors: active) { .otl-scrub-marks line { stroke: CanvasText; } .otl-scrub-marks circle { fill: CanvasText; } }
@media print { .otl-scrub-card, .otl-scrub-marks { display: none; } }
`;
