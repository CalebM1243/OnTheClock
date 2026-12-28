import { NARROW_CSS } from "../site/narrow.styles";

/** The "Who should I start?" page's styles, over the shared site look. */
export const START_CSS = `${NARROW_CSS}
.ot-start-answer h2 { font: 700 var(--ot-text-title)/1.1 var(--ot-font-head); overflow-wrap: anywhere; }
.ot-start-answer p { margin: var(--ot-space-2) 0 0; }
.ot-start-list, .ot-start-found { list-style: none; margin: 0 0 var(--ot-space-3); padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ot-start-list li { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; align-items: center; gap: var(--ot-space-1) var(--ot-space-2); padding: 8px 4px 8px 12px; border-radius: var(--ot-radius-md); background: linear-gradient(90deg, color-mix(in srgb, color-mix(in srgb, var(--team) 20%, var(--ot-inset)) var(--ot-team-wash), var(--ot-inset)), var(--ot-inset) 62%); }
.ot-start-points { font: 700 var(--ot-text-title)/1 var(--ot-font-head); font-variant-numeric: tabular-nums; text-align: right; }
.ot-start-points small { display: block; font: 500 var(--ot-text-xs)/1.3 var(--ot-font); color: var(--ot-text-2); }
.ot-start-why { max-width: 9em; font-size: var(--ot-text-sm); font-weight: 600; text-align: right; }
.ot-start-remove { grid-column: 3; grid-row: 1; width: 44px; height: 44px; padding: 0; border: 0; border-radius: var(--ot-radius-md); background: none; color: var(--ot-muted); font-size: var(--ot-text-lg); line-height: 1; cursor: pointer; }
.ot-start-remove:hover { color: var(--ot-text); background: var(--ot-raised); }
.ot-start-notes { grid-column: 1 / -1; margin: 0; padding-right: 8px; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.ot-start-search { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ot-start-search label, .ot-start-scoring label { display: flex; flex-direction: column; gap: var(--ot-space-1); }
.ot-start-found { margin: 0; }
@media (min-width: 17.01em) and (max-width: 359px) { .ot-start-list li { grid-template-columns: minmax(0, 1fr) auto; } .ot-start-remove { grid-column: 2; } .ot-start-list li > .ot-start-points, .ot-start-list li > .ot-start-why { grid-column: 1 / -1; justify-self: end; max-width: none; } }
@media (max-width: 17em) { .ot-start-list li { grid-template-columns: minmax(0, 1fr) auto; } .ot-start-list li > .op-cell { grid-column: 1 / -1; } .ot-start-remove { grid-column: 2; grid-row: auto; } }
.ot-start-found button { display: flex; width: 100%; min-height: 56px; padding: 6px 12px; text-align: left; align-items: center; border: 1px solid transparent; border-radius: var(--ot-radius-md); background: var(--ot-inset); color: var(--ot-text); }
.ot-start-found button:hover { border-color: var(--ot-accent-line); background: var(--ot-raised); }
.ot-start-scoring { display: grid; gap: var(--ot-space-3); grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); }
`;
