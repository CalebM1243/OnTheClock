/** The team view's own styles, over the player view's frame (player/styles.ts). */
export const TEAM_CSS = `
.otm-head { position: relative; display: grid; grid-template-columns: auto minmax(0, 1fr) var(--ot-control); gap: 0 var(--ot-space-4); align-items: center; padding: var(--ot-space-5) var(--ot-space-3) var(--ot-space-4) var(--ot-space-4); touch-action: none; }
@media (max-width: 699px) and (min-height: 560px) { .otm-head { position: sticky; top: 0; z-index: 3; background: var(--ot-surface); } }
.otm-head h2 { font-family: var(--ot-font-head); font-size: min(var(--ot-text-title), 9vw); font-weight: 700; line-height: 1.05; overflow-wrap: anywhere; }
.otm .otm-yours { font-size: var(--ot-text-sm); font-weight: 600; }
.otm .otm-record { margin-top: 6px; font-weight: 700; font-variant-numeric: tabular-nums; }
.otm .otm-points { color: var(--ot-text-2); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otm-part h3, .otm .omn h3 { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; line-height: 1.3; margin-bottom: var(--ot-space-2); }
.otm .otm-line strong { white-space: nowrap; font-variant-numeric: tabular-nums; }
.otm-rows { margin: 0; padding: 0; list-style: none; }
.otm-rows li { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px var(--ot-space-3); padding: 6px 0; border-top: 1px solid var(--ot-line); }
.otm-week { flex: none; width: 4.2em; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otm-what { flex: 1 1 7em; min-width: 0; overflow-wrap: anywhere; }
.otm-what [data-result="W"] { color: var(--ot-good); font-weight: 600; }
.otm-what [data-result="L"] { color: var(--ot-bad); font-weight: 600; }
.otm-score { flex: none; color: var(--ot-text-2); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otm .otl-stand-players { margin: 0; padding: 0; list-style: none; }
.otm .otl-stand-players li { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 52px; padding: 6px 0; box-sizing: border-box; border-top: 1px solid var(--ot-line); }
.otm .otl-stand-who { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; gap: 2px; overflow-wrap: anywhere; }
.otm .otl-stand-ir { padding: 0 6px; border-radius: var(--ot-radius-sm); background: var(--ot-raised); color: var(--ot-text-2); font-size: var(--ot-text-xs); }
.otm .otl-stand-wait { color: var(--ot-text-2); }
`;
