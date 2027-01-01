import { WIDE_FROM } from "../site/wide";

/** The extension page's own styles, over the shared site look and the stats page's. */
export const GETEXT_CSS = `
/* The frame is as wide as every other page's (#1308); reading text stays narrow. */
.ots-frame > :not(.ots-header, .ot-sitefoot) { max-width: 760px; }
@media ${WIDE_FROM} { .ots-frame > :not(.ots-header, .ot-sitefoot) { max-width: none; } }
.ots-card p, .ote-get p, .ote-steps { color: var(--ot-text-2); overflow-wrap: anywhere; } .ote-get p { margin: 0 0 var(--ot-space-4); max-width: 56ch; }
.ote-top { display: grid; gap: var(--ot-space-5); margin: 0 0 var(--ot-space-5); }
.ote-top > * { min-width: 0; } .ote-phone .ot-btn { white-space: normal; max-width: 100%; }
.ote-get .ots-title { margin: 0 0 var(--ot-space-3); }
.ote-download { display: inline-flex; align-items: center; min-height: 48px; text-decoration: none; }
.ote-get #ote-version { margin: 0; overflow-wrap: anywhere; font-size: var(--ot-text-xs); }
.ote-phone { border-radius: var(--ot-radius-lg); padding: var(--ot-space-4); margin-bottom: var(--ot-space-4); background: var(--ot-surface); box-shadow: var(--ot-card-shadow); }
.ote-phone [role="status"] + .ot-btn { margin-top: var(--ot-space-3); }
.ote-anyway { margin: 0 0 var(--ot-space-5); } .ote-anyway > summary { min-height: 44px; display: flex; align-items: center; cursor: pointer; font-weight: 600; text-decoration: underline; text-underline-offset: 3px; }
.ote-anyway #ote-version { overflow-wrap: anywhere; font-size: var(--ot-text-xs); }
.ote-phone [role="status"] { margin: var(--ot-space-2) 0 0; } .ote-phone [role="status"]:empty { display: none; }
/* The drawing: a window, the room's board and our panel. Decoration only. */
.ote-art { align-self: center; display: grid; grid-template-columns: minmax(0, 1fr) 34%; gap: 10px; padding: 0 12px 12px; border-radius: var(--ot-radius-lg); background: var(--ot-inset); box-shadow: 0 0 0 1px var(--ot-line); font-style: normal; }
.ote-art i, .ote-art em, .ote-art u { font-style: normal; text-decoration: none; }
.ote-art-bar { grid-column: 1 / -1; display: flex; align-items: center; gap: 6px; height: 34px; } .ote-art-bar i { width: 9px; height: 9px; border-radius: 50%; background: var(--ot-line-strong); } .ote-art-bar b { flex: 1; height: 16px; margin-left: 8px; border-radius: var(--ot-radius-pill); background: var(--ot-surface); }
@media (forced-colors: active) { .ote-art-bar i, .ote-art-bar b { border: 1px solid CanvasText; } }
.ote-art-board { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; } .ote-art-board i { display: grid; place-items: center; min-height: 44px; border-radius: var(--ot-radius-sm); background: color-mix(in srgb, var(--pos) 20%, var(--ot-pos-ground)); color: var(--pos); font: 700 var(--ot-text-base)/1 var(--ot-font-head); } .ote-art-board [data-pos=""] { background: var(--ot-surface); }
.ote-art-panel { display: flex; flex-direction: column; gap: 9px; padding: 12px 10px; border-radius: var(--ot-radius-md); background: var(--ot-surface); box-shadow: 0 0 0 2px var(--ot-accent-mark); }
.ote-art-panel strong { font: 700 var(--ot-text-base)/1 var(--ot-font-head); color: var(--ot-text); } .ote-art-panel em { height: 34px; border-radius: var(--ot-radius-sm); background: var(--ot-accent); } .ote-art-panel u { height: 8px; border-radius: 2px; background: var(--ot-line-strong); }
.ote-steps { list-style: none; counter-reset: step; margin: var(--ot-space-4) 0 0; padding: 0; display: grid; gap: var(--ot-space-5) var(--ot-space-6); }
.ote-steps li { counter-increment: step; display: grid; grid-template-columns: 40px minmax(0, 1fr); gap: var(--ot-space-3); align-items: start; line-height: 1.5; }
.ote-steps li::before { content: counter(step); display: grid; place-items: center; width: 40px; height: 40px; border-radius: 50%; background: color-mix(in srgb, var(--ot-accent) 18%, var(--ot-surface)); color: var(--ot-accent-text); font: 700 var(--ot-text-lg)/1 var(--ot-font-head); }
.ote-after { display: grid; gap: var(--ot-space-3); } .ote-after p { margin: 0; }
@media (min-width: 860px) {
  .ote-top { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: var(--ot-space-8); margin: var(--ot-space-5) 0 var(--ot-space-6); }
  .ote-steps, .ote-after { grid-template-columns: 1fr 1fr; }
}
@media ${WIDE_FROM} { .ote-steps { grid-template-columns: repeat(3, 1fr); } }
.ote-check summary { cursor: pointer; min-height: var(--ot-control); display: flex; align-items: center; font-size: var(--ot-text-xs); }
.ote-check p { overflow-wrap: anywhere; font-size: var(--ot-text-xs); }
`;
