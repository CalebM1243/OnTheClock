/** The Week recap tab's own styles (the cards and buttons come from the shared ones). */
export const STORY_CSS = `
.otw-pick select { max-width: 100%; }
.otw-pick { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); align-items: center; margin: 0 0 var(--ot-space-3); }
.otw-lead h2 { margin-bottom: var(--ot-space-2); }
.otw-game { border-top: 1px solid var(--ot-line); padding: var(--ot-space-3) 0 0; margin-top: var(--ot-space-3); }
.otw-game h3 { margin: 0 0 2px; font-size: var(--ot-text-base); overflow-wrap: anywhere; }
.otw-score { overflow-wrap: anywhere; margin: 0 0 var(--ot-space-2); color: var(--ot-text-2); font-variant-numeric: tabular-nums; }
.otw-score strong { color: var(--ot-text); }
.otw-game p { margin: 0 0 var(--ot-space-2); overflow-wrap: anywhere; }
.otw-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otw-list li { overflow-wrap: anywhere; }
.otw-power { width: 100%; table-layout: fixed; border-collapse: collapse; font-variant-numeric: tabular-nums; }
.otw-power th, .otw-power td { overflow-wrap: anywhere; }
.otw-power th, .otw-power td { text-align: left; padding: var(--ot-space-2) var(--ot-space-2) var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); }
.otw-power td:first-child, .otw-power th:first-child { width: 3.2em; }
.otw-power th:nth-child(3), .otw-power td:nth-child(3) { width: 4.5em; }
.otw-power th:last-child, .otw-power td:last-child { width: 4em; }
.otw-power td:last-child, .otw-power th:last-child { text-align: right; padding-right: 0; }
.otw-tag { display: inline-block; padding: 0 var(--ot-space-2); border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); font-size: var(--ot-text-xs); color: var(--ot-text-2); }
.otw-copy .otl-refresh { min-height: 44px; }
.otw-copy { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); align-items: center; }
.otw-chat { white-space: pre-wrap; background: var(--ot-inset); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); padding: var(--ot-space-3); margin: var(--ot-space-3) 0; overflow-wrap: anywhere; }
.ots-frame .otl-table.otw-power th:nth-child(2), .ots-frame .otl-table.otw-power td.otw-name { text-align: left; font-weight: 600; }
`;
