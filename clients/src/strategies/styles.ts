/** The strategies page's own styles, on top of the stats page's (`stats/styles.ts`).
 * Verdict colours are the shared good/bad text tokens (>= 4.5:1 on the card). */
export const STRATEGIES_CSS = `
.otg-body table { display: table; table-layout: fixed; }
.otg-body th, .otg-body td { white-space: normal; overflow-wrap: anywhere; }
/* Five equal columns on a small phone: small plain headings keep their words whole. */
@media (max-width: 480px) { .ots-frame .otg-body th { letter-spacing: 0; text-transform: none; padding-left: 2px; padding-right: 2px; } }
.otg-head { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); flex-wrap: wrap; }
.otg-head h3 { margin: 0; }
.otg-rule { margin: 6px 0; color: var(--ot-text); font-size: var(--ot-text-base); }
.otg-verdict { font-size: var(--ot-text-xs); font-weight: 700; padding: 2px 10px; border-radius: var(--ot-radius-pill); border: 1px solid currentColor; white-space: nowrap; }
.otg-helps, .otg-leans-helps { color: var(--ot-good); }
.otg-hurts, .otg-leans-hurts { color: var(--ot-bad); }
.otg-mixed, .otg-maybe-helps, .otg-maybe-hurts, .otg-noise, .otg-too-small { color: var(--ot-muted); }
.otg-evidence { margin: var(--ot-space-1) 0 0; color: var(--ot-faint); font-size: var(--ot-text-sm); }
.otg-pending { color: var(--ot-link); }
.otg-caption { caption-side: top; text-align: left; color: var(--ot-muted); font-size: var(--ot-text-sm); padding-bottom: var(--ot-space-1); }
.otg-weeks { color: var(--ot-faint); font-weight: 400; }
.otg-group h3 { margin: 0 0 var(--ot-space-2); }
.otg-count { color: var(--ot-faint); font-weight: 400; font-size: var(--ot-text-sm); margin-left: 4px; }
.otg-rows { display: flex; flex-direction: column; }
.ots-frame .otg-row { margin: 0; border-top: 1px solid var(--ot-line); }
.otg-row:first-child { border-top: 0; }
.otg-row > summary::after { content: "+"; margin-left: auto; color: var(--ot-faint); font-weight: 700; }
.otg-row[open] > summary::after { content: "\\2212"; }
.otg-row > summary { display: flex; flex-wrap: wrap; align-items: center; gap: 2px var(--ot-space-3); min-height: 44px; padding: 8px 0; cursor: pointer; line-height: 1.3; }
.otg-name { font-weight: 650; }
.otg-effects { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otg-body { padding: 0 0 var(--ot-space-3); }
.otg-fold > summary { cursor: pointer; min-height: 44px; display: flex; align-items: center; font-weight: 600; }
`;
