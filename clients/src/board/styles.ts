/** The prep board's styles, over the stats and league pages' frame and cards. Colour
 * is never the only signal: every badge and tier also says what it is in words. */
export const BOARD_CSS = `

.otb-views { flex-wrap: wrap; }

.ots-card.otb-section { border: 0; padding: var(--ot-space-2) 0 0; }
.otb-about { color: var(--ot-muted); font-size: 14px; }
.otb-about p { margin: 0 0 var(--ot-space-2); max-width: 75ch; }
.otb-section h2 { display: flex; align-items: center; gap: 6px; }
.otb-up h2 { color: var(--ot-pos-rb); }
.otb-down h2 { color: var(--ot-bad); }
.otb-filters { display: flex; flex-wrap: wrap; gap: 12px; align-items: end; justify-content: space-between; margin-bottom: 6px; }
.otb-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.otb-chip { display: inline-flex; align-items: center; gap: 7px; min-height: 44px; min-width: 52px; padding: 0 14px; border-radius: var(--ot-radius-pill); border: 1px solid var(--ot-line); background: transparent; color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otb-chip:hover { border-color: var(--ot-muted); }
.otb-chip[class*="otb-pos-"]::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: var(--pos); flex: none; }
.otb-chip.otb-pos-QB { --pos: var(--ot-pos-qb); } .otb-chip.otb-pos-RB { --pos: var(--ot-pos-rb); } .otb-chip.otb-pos-WR { --pos: var(--ot-pos-wr); } .otb-chip.otb-pos-TE { --pos: var(--ot-accent); } .otb-chip.otb-pos-K { --pos: var(--ot-pos-k); } .otb-chip.otb-pos-DEF { --pos: var(--ot-pos-def); }
.otb-chip.otb-pos-all::before { content: none; }
.otb-chip[aria-pressed="true"] { background: var(--ot-raised); border-color: var(--ot-text-2); color: var(--ot-text); }
.otb-search { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--ot-text-2); min-width: 220px; }
.otb-search input { min-height: 44px; padding: 0 12px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line); background: transparent; color: var(--ot-text); font: inherit; }
.otb-count { color: var(--ot-muted); font-size: 13px; margin: 6px 0 0 !important; }
.otb-tier { --tier: var(--ot-accent); margin-top: var(--ot-space-5); }
.otb-tier-1 { --tier: var(--ot-accent); } .otb-tier-2 { --tier: var(--ot-pos-qb); } .otb-tier-3 { --tier: var(--ot-pos-wr); } .otb-tier-4 { --tier: var(--ot-pos-rb); }
.otb-tier-5 { --tier: var(--ot-pos-k); } .otb-tier-6 { --tier: var(--ot-accent-text); } .otb-tier-7 { --tier: var(--ot-pos-teal); } .otb-tier-8 { --tier: var(--ot-pos-orange); }
.otb-tier h3, .otb-group h3 { margin: 0; padding: var(--ot-space-2) 0; display: flex; align-items: baseline; gap: var(--ot-space-3); font-size: var(--ot-text-sm); border-bottom: 2px solid var(--tier); }
.otb-tier-badge { color: var(--tier); font-weight: 800; letter-spacing: .1em; text-transform: uppercase; font-size: var(--ot-text-xs); }
.otb-tier-drop { margin-left: auto; color: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otb-tier-out { --tier: var(--ot-muted); opacity: .85; }
.otb-injured { color: var(--ot-text); border: 1px solid var(--ot-line-strong); font-weight: 700; }
.otb-hurt { color: var(--ot-text-2); }
.otb-tier-size { color: var(--ot-muted); font-weight: 500; font-size: 13px; }
.otb-rows { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otb-row { display: grid; grid-template-columns: 36px minmax(0, 1fr) 72px 170px 64px 68px; gap: 2px var(--ot-space-3); align-items: center; padding: var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); }
.otb-nums { display: contents; }
.otb-cols { display: grid; grid-template-columns: 36px minmax(0, 1fr) 72px 170px 64px 68px; gap: 0 var(--ot-space-3); margin-top: var(--ot-space-3); color: var(--ot-faint); font-size: var(--ot-text-xs); letter-spacing: .08em; text-transform: uppercase; font-weight: 700; }
.otb-cols .otb-num { text-align: right; }
.otb-num { text-align: right; font-variant-numeric: tabular-nums; color: var(--ot-text); font-size: var(--ot-text-sm); }
.otb-num small, .otb-valnum small { display: none; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otb-val { display: flex; align-items: center; gap: var(--ot-space-2); }
.otb-bar { flex: 1; height: 4px; border-radius: 2px; background: var(--ot-line); overflow: hidden; }
.otb-bar i { display: block; height: 100%; background: var(--tier, var(--ot-accent)); border-radius: 2px; }
.otb-valnum { width: 32px; text-align: right; font-variant-numeric: tabular-nums; font-size: var(--ot-text-sm); font-weight: 650; }
.otb-row:hover { background: var(--ot-surface); }
.otb-rank { font-variant-numeric: tabular-nums; color: var(--ot-muted); font-weight: 600; font-size: var(--ot-text-sm); text-align: right; }
.otb-main { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.otb-name { font-weight: 650; display: flex; align-items: center; flex-wrap: wrap; gap: var(--ot-space-2); }
.otb-pos { font-size: var(--ot-text-xs); font-weight: 700; padding: 1px 6px; border-radius: 4px; background: var(--ot-line); color: var(--ot-text); letter-spacing: .02em; }
.otb-pos-QB { background: var(--ot-pos-qb); color: var(--ot-bg); } .otb-pos-RB { background: var(--ot-pos-rb); color: var(--ot-bg); } .otb-pos-WR { background: var(--ot-pos-wr); color: var(--ot-bg); }
.otb-pos-TE { background: var(--ot-accent); color: var(--ot-bg); } .otb-pos-K { background: var(--ot-pos-k); color: var(--ot-bg); } .otb-pos-DEF { background: var(--ot-pos-def); color: var(--ot-bg); }
.otb-team { color: var(--ot-muted); font-size: 13px; font-weight: 500; }
.otb-facts { display: flex; flex-wrap: wrap; gap: 4px 14px; color: var(--ot-text-2); font-size: 13px; font-variant-numeric: tabular-nums; }
.otb-badges { display: flex; flex-wrap: wrap; gap: 6px; }
.otb-badges:empty { display: none; }
.otb-badge { font-size: var(--ot-text-xs); font-weight: 650; padding: 1px 7px; border-radius: var(--ot-radius-pill); border: 1px solid currentColor; }
.otb-sleeper, .otb-rise { color: var(--ot-pos-rb); background: var(--ot-good-bg); }
.otb-overvalued, .otb-fall { color: var(--ot-bad); background: var(--ot-bad-bg); }
.otb-hurt-notice { margin: var(--ot-space-2) 0; padding: var(--ot-space-2) var(--ot-space-3); border-left: 3px solid var(--ot-bad); background: var(--ot-bad-bg); color: var(--ot-text); font-weight: 600; }
.otb-link { background: none; border: 0; padding: 0 var(--ot-space-2); min-height: 44px; min-width: 44px; color: var(--ot-link); text-decoration: underline; cursor: pointer; font: inherit; }
.otb-tag-target { color: var(--ot-accent); background: var(--ot-accent-bg); }
.otb-tag-avoid { color: var(--ot-bad); background: var(--ot-bad-bg); }
.otb-tag-sleeper { color: var(--ot-pos-teal); background: var(--ot-good-bg); }
.otb-tag-watch { color: var(--ot-pos-k); background: var(--ot-raised); }
.otb-note { color: var(--ot-text-2); font-size: 13px; font-style: italic; overflow-wrap: anywhere; }
.otb-edit { min-height: 44px; min-width: 56px; padding: 0 var(--ot-space-3); border-radius: var(--ot-radius-md); border: 1px solid transparent; background: transparent; color: var(--ot-muted); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otb-edit:hover, .otb-edit[aria-expanded="true"] { color: var(--ot-accent); border-color: var(--ot-accent-line); }
.otb-editor { grid-column: 1 / -1; display: flex; flex-direction: column; gap: 8px; padding: 10px 0 2px; border-top: 1px solid var(--ot-line); margin-top: 6px; }
.otb-editor fieldset { border: 0; padding: 0; margin: 0; display: flex; flex-wrap: wrap; gap: 6px; }
.otb-editor legend { font-size: 13px; color: var(--ot-text-2); margin-bottom: 6px; padding: 0; }
.otb-tagpick { display: inline-flex; align-items: center; gap: 6px; min-height: 40px; padding: 0 12px; border-radius: 999px; border: 1px solid var(--ot-line); cursor: pointer; font-size: 14px; }
.otb-tagpick { position: relative; }
.otb-tagpick input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
.otb-tagpick::before { content: ""; width: 14px; height: 14px; border-radius: 50%; border: 2px solid currentColor; box-sizing: border-box; }
.otb-tagpick:has(input:checked)::before { background: currentColor; box-shadow: inset 0 0 0 2px var(--ot-bg); }
.otb-tagpick.otb-tag-none { color: var(--ot-text-2); }
.otb-tagpick:has(input:checked) { border-color: currentColor; box-shadow: inset 0 0 0 1px currentColor; }
.otb-editor > label { font-size: 13px; color: var(--ot-text-2); }
.otb-editor textarea { border-radius: 10px; border: 1px solid var(--ot-line); background: var(--ot-surface); color: var(--ot-text); font: inherit; padding: 8px 10px; resize: vertical; }
.otb-editor-buttons { display: flex; gap: 8px; flex-wrap: wrap; }
.otb-editor-buttons button { min-height: 44px; padding: 0 16px; border-radius: 10px; border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
.otb-editor-buttons .otb-quiet { background: transparent; color: var(--ot-text-2); border: 1px solid var(--ot-line); font-weight: 600; }
.otb-file { margin: 0 0 var(--ot-space-3, 12px); }
.otb-file-input { position: absolute; width: 1px; height: 1px; opacity: 0; pointer-events: none; }
.otb-file-confirm { margin-top: 8px; padding: 10px 12px; border: 1px solid var(--ot-line); border-radius: 10px; }
.otb-editor-buttons button:disabled { opacity: .6; cursor: wait; }
.otb-chip[class*="otb-pos-"] { background: transparent; color: var(--ot-text-2); }
.otb-chip[class*="otb-pos-"][aria-pressed="true"] { background: var(--ot-raised); border-color: var(--ot-text-2); color: var(--ot-text); }
.otb-empty { color: var(--ot-muted); font-size: 14px; }
.otb-group { margin-top: 14px; }
.otb-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.otb-chip:focus-visible, .otb-edit:focus-visible, .otb-search input:focus-visible, .otb-editor textarea:focus-visible, .otb-editor button:focus-visible, .otb-tagpick:has(input:focus-visible), .otb-links a:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
@media (prefers-reduced-motion: no-preference) { .otb-row { transition: border-color .15s; } }
@media (max-width: 520px) { .otb-row { grid-template-columns: 28px minmax(0, 1fr) auto; grid-template-areas: "rank main edit" ". nums nums"; } .otb-rank { grid-area: rank; } .otb-main { grid-area: main; } .otb-edit { grid-area: edit; } .otb-nums { grid-area: nums; display: flex; align-items: center; gap: var(--ot-space-4); } .otb-num small, .otb-valnum small { display: inline; } .otb-num { text-align: left; } .otb-val { flex: 1; } .otb-valnum { width: auto; } .otb-cols { display: none; } .otb-tier-drop { display: none; } }
@media (max-width: 520px) { .otb-views { flex-wrap: nowrap; width: 100%; } .otb-views button { flex: 1 1 auto; min-width: 0; padding: 0 4px; font-size: 12.5px; white-space: nowrap; } .otb-chips { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; margin: 0 -2px; padding: 2px; } .otb-chips::-webkit-scrollbar { display: none; } .otb-chip { flex: none; min-width: 0; padding: 0 12px; } .otb-search { min-width: 0; width: 100%; } .otb-search-label { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; } }
@media (max-width: 400px) { .otb-views { overflow-x: auto; scrollbar-width: none; } .otb-views::-webkit-scrollbar { display: none; } .otb-views button { flex: none; padding: 0 10px; font-size: 12px; } }
.ots-frame .otb-about { margin: 0; } .otb-section { gap: 0; } .otb-section h2 { margin: 0 0 var(--ot-space-1); } .otb-filters { gap: var(--ot-space-2); margin-bottom: 0; } .otb-count { margin: var(--ot-space-1) 0; } .otb-about summary { min-height: 44px; line-height: 44px; padding: 0; }
`;
