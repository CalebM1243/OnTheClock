/** The stats chart's styles. */
export const CHART_CSS = `
.otpc { display: grid; gap: var(--ot-space-3); padding: var(--ot-space-3); }
.otpc-row { display: flex; flex-wrap: wrap; align-items: end; gap: var(--ot-space-2) var(--ot-space-3); }
@media (max-width: 600px) {
  .otpc-pairs { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; margin-inline: calc(-1 * var(--ot-space-3)); padding: 2px var(--ot-space-3); }
  .otpc-pairs > button { flex: none; }
  .otpc-sides { display: grid; grid-template-columns: 1fr 1fr; }
  .otpc-sides select { width: 100%; }
}
.otpc-note { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-frame .otpc-link { min-height: 44px; padding: 0; border: 0; background: none; box-shadow: none; color: var(--ot-link); font: inherit; font-weight: 600; cursor: pointer; }
.otpc-plot { border-radius: var(--ot-radius-md); }
.otpc-plot svg { display: block; max-width: 100%; overflow: visible; }
.otpc-axes line { stroke: var(--ot-line); }
.otpc-axes text, .otpc-corner { fill: var(--ot-muted); font-size: var(--ot-text-xs); }
.otpc-corner { font-weight: 700; }
.otpc-line { stroke: var(--ot-text); stroke-width: 1.5; stroke-dasharray: 6 4; }
.otpc-was { stroke: var(--ot-muted); stroke-width: 1; }
.otpc-ring { fill: none; stroke: var(--ot-accent-mark); stroke-width: 3; }
.otpc-hit { fill: transparent; }
.otpc-dot { fill: var(--ot-muted); stroke: var(--ot-surface); stroke-width: 1; cursor: pointer; }
.otpc-qb { fill: var(--ot-pos-qb); } .otpc-rb { fill: var(--ot-pos-rb); } .otpc-wr { fill: var(--ot-pos-wr); } .otpc-te { fill: var(--ot-pos-te); }
.otpc-face { clip-path: circle(50%); cursor: pointer; }
.otpc-names text { fill: var(--ot-text); font-size: var(--ot-text-xs); font-weight: 600; paint-order: stroke; stroke: var(--ot-surface); stroke-width: 3; pointer-events: none; }
.otpc-card { min-height: 3em; }
.otpc-who, .otpc-list li { position: relative; display: flex; align-items: center; gap: var(--ot-space-2); padding: var(--ot-space-1) 0; }
.otpc-words { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; font-weight: 600; }
.otpc-words > span { font-weight: 400; }
.otpc-list { margin: 0; padding: 0; list-style: none; }
.otpc-list li { border-top: 1px solid var(--ot-line); }
.otpc h2 { margin: 0; font-size: var(--ot-text-md); }
.otpc button:disabled { opacity: .45; cursor: default; }
@media (forced-colors: active) { .otpc-dot { forced-color-adjust: none; fill: CanvasText; stroke: Canvas; } }
`;
