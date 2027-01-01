/** The strategies page's own styles, on top of the stats page's (`stats/styles.ts`).
 * Verdict colours are the shared good/bad text tokens (>= 4.5:1 on the card). */
export const STRATEGIES_CSS = `
.otg-head { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); flex-wrap: wrap; }
.otg-head h3 { margin: 0; }
.ots-card .otg-finding { margin: 6px 0 var(--ot-space-2); color: var(--ot-text); font-size: var(--ot-text-base); max-width: 75ch; }
.ots-card .otg-more-said { margin: 0 0 var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-base); max-width: 75ch; }
.otg-verdict { font-size: var(--ot-text-xs); font-weight: 700; padding: 2px 10px; border-radius: var(--ot-radius-sm); border: 1px solid currentColor; white-space: nowrap; }
.otg-helps { color: var(--ot-good); }
.otg-hurts { color: var(--ot-bad); }
.otg-mixed, .otg-maybe-helps, .otg-maybe-hurts, .otg-noise, .otg-too-small { color: var(--ot-muted); }
.otg-pending { color: var(--ot-link); }
.ots-card .otg-caption { margin: var(--ot-space-3) 0 var(--ot-space-2); color: var(--ot-text-2); font-size: var(--ot-text-sm); font-weight: 600; }
.otg-seasons { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(min(280px, 100%), 1fr)); gap: var(--ot-space-3); font-size: var(--ot-text-sm); line-height: 1.45; font-variant-numeric: tabular-nums; }
.otg-seasons li { display: grid; gap: 2px; align-content: start; } .otg-seasons b { font-weight: 650; }
.otg-answer { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otg-answer h2 { margin: 0; display: block; font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); text-wrap: balance; }
.otg-dated { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
h4.otg-name { margin: 0; font-family: inherit; }
.otg-row summary { scroll-margin-top: var(--ot-space-2); }
.otg-key { margin: var(--ot-space-1) 0 0; display: flex; flex-wrap: wrap; gap: 4px var(--ot-space-4); color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otg-key span[class]::before { content: ""; display: inline-block; width: 14px; height: 7px; margin-right: 6px; border-radius: 2px; background: currentColor; }
.otg-key span.otg-less::before { background: var(--ot-loss); } .otg-key span.otg-more::before { background: var(--ot-gain); }
.otg-group h3 { margin: 0 0 var(--ot-space-2); font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.otg-count { color: var(--ot-muted); font-weight: 400; margin-left: 4px; }
.otg-rows { container-type: inline-size; display: flex; flex-direction: column; }
.ots-frame .otg-row { margin: 0; border-top: 1px solid var(--ot-line); }
.ots-frame .otg-row:first-child { border-top: 0; }
.otg-row > summary { display: grid; grid-template-columns: 20px minmax(0, 1fr) auto; align-items: center; gap: 4px 10px; min-height: 60px; box-sizing: border-box; padding: 10px 0; cursor: pointer; line-height: 1.3; }
.otg-name { font-weight: 650; font-size: var(--ot-text-base); color: var(--ot-text); }
.otg-effects { grid-column: 2 / -1; color: var(--ot-text-2); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otg-row > summary > .otg-verdict { grid-area: 1 / 3; }
.otg-bars { grid-column: 2 / -1; position: relative; display: grid; gap: 3px; align-content: center; height: 19px; }
.otg-bars::before { content: ""; position: absolute; left: var(--zero); top: 0; bottom: 0; width: 1px; background: var(--ot-axis); }
.otg-bars i { position: relative; height: 8px; border-radius: 2px; min-width: 2px; } .otg-bars .otg-less { background: var(--ot-loss); } .otg-bars .otg-more { background: var(--ot-gain); }
@container (min-width: 45em) {
  .otg-row > summary { grid-template-columns: 20px 190px minmax(0, 1fr) 215px 104px; }
  .otg-bars { grid-area: 1 / 3; } .otg-effects { grid-area: 1 / 4; } .otg-row > summary > .otg-verdict { grid-area: 1 / 5; justify-self: end; }
}
/* Large text on a phone: the verdict stands under the name, not over its end. */
@container (max-width: 16em) {
  .otg-row > summary > .otg-verdict { grid-area: auto / 2; justify-self: start; }
}
.otg-body { padding: 0 0 var(--ot-space-3); }
.otg-body .otg-on { margin: 0; }
.otg-on a { display: inline-flex; align-items: center; min-height: 44px; }
.otg-body summary { min-height: 44px; display: flex; align-items: center; cursor: pointer; }
.otg-fold .ots-source { display: inline-flex; align-items: center; min-height: 44px; }
.otg-fold > summary { cursor: pointer; min-height: 44px; display: flex; align-items: center; font-weight: 600; }
@media (forced-colors: active) { .otg-bars::before { border-left: 1px solid; } .otg-bars i, .otg-key span[class]::before { forced-color-adjust: none; background: CanvasText !important; } }
`;
