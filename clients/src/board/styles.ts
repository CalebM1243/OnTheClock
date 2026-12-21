/** The prep board's styles, over the stats and league pages' frame and cards. Colour
 * is never the only signal: every badge and tier also says what it is in words. */
export const BOARD_CSS = `

.otb-views { flex-wrap: wrap; }
.otb-format { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; padding: 14px; border-radius: 16px; background: linear-gradient(120deg, var(--ot-accent-bg) 0%, var(--ot-surface) 60%); border: 1px solid #3a3020; }
@media (max-width: 640px) { .otb-format { grid-template-columns: 1fr 1fr; } }
.otb-format label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; font-weight: 600; color: var(--ot-accent-text); letter-spacing: .02em; text-transform: uppercase; }
.otb-format select { min-height: 44px; padding: 0 10px; border-radius: 10px; border: 1px solid var(--ot-line); background: var(--ot-inset); color: var(--ot-text); font: inherit; font-size: 15px; text-transform: none; letter-spacing: 0; }
.otb-about { margin: 0; color: var(--ot-muted); font-size: 14px; }
.otb-section h2 { display: flex; align-items: center; gap: 6px; }
.otb-up h2 { color: var(--ot-pos-rb); }
.otb-down h2 { color: var(--ot-bad); }
.otb-filters { display: flex; flex-wrap: wrap; gap: 12px; align-items: end; justify-content: space-between; margin-bottom: 6px; }
.otb-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.otb-chip { min-height: 44px; min-width: 52px; padding: 0 14px; border-radius: 999px; border: 1px solid var(--ot-line); background: var(--ot-inset); color: var(--ot-text-2); font: inherit; font-weight: 600; cursor: pointer; }
.otb-chip[aria-pressed="true"] { background: var(--ot-accent); border-color: var(--ot-accent); color: var(--ot-accent-ink); }
.otb-chip.otb-pos-QB[aria-pressed="true"] { background: var(--ot-pos-qb); border-color: var(--ot-pos-qb); color: var(--ot-bg); }
.otb-chip.otb-pos-RB[aria-pressed="true"] { background: var(--ot-pos-rb); border-color: var(--ot-pos-rb); color: var(--ot-bg); }
.otb-chip.otb-pos-WR[aria-pressed="true"] { background: var(--ot-pos-wr); border-color: var(--ot-pos-wr); color: var(--ot-bg); }
.otb-chip.otb-pos-TE[aria-pressed="true"] { background: var(--ot-accent); border-color: var(--ot-accent); color: var(--ot-bg); }
.otb-chip.otb-pos-K[aria-pressed="true"] { background: var(--ot-pos-k); border-color: var(--ot-pos-k); color: var(--ot-bg); }
.otb-chip.otb-pos-DEF[aria-pressed="true"] { background: var(--ot-pos-def); border-color: var(--ot-pos-def); color: var(--ot-bg); }
.otb-search { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--ot-text-2); min-width: 220px; }
.otb-search input { min-height: 44px; padding: 0 12px; border-radius: 10px; border: 1px solid var(--ot-line); background: var(--ot-inset); color: var(--ot-text); font: inherit; }
.otb-count { color: var(--ot-muted); font-size: 13px; margin: 6px 0 0 !important; }
.otb-tier { --tier: var(--ot-accent); margin-top: 16px; border-left: 4px solid var(--tier); padding-left: 12px; border-radius: 4px; }
.otb-tier-1 { --tier: var(--ot-accent); } .otb-tier-2 { --tier: var(--ot-pos-qb); } .otb-tier-3 { --tier: var(--ot-pos-wr); } .otb-tier-4 { --tier: var(--ot-pos-rb); }
.otb-tier-5 { --tier: var(--ot-pos-k); } .otb-tier-6 { --tier: var(--ot-accent-text); } .otb-tier-7 { --tier: var(--ot-pos-teal); } .otb-tier-8 { --tier: var(--ot-pos-orange); }
.otb-tier h3, .otb-group h3 { margin: 0 0 6px; display: flex; align-items: baseline; gap: 10px; font-size: 16px; }
.otb-tier-out { --tier: var(--ot-muted); opacity: .85; }
.otb-injured { color: var(--ot-text); border: 1px solid var(--ot-line-strong); font-weight: 700; }
.otb-hurt { color: var(--ot-text-2); }
.otb-tier-badge { color: var(--tier); font-weight: 800; letter-spacing: .02em; text-transform: uppercase; font-size: 14px; }
.otb-tier-size { color: var(--ot-muted); font-weight: 500; font-size: 13px; }
.otb-rows { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.otb-row { display: grid; grid-template-columns: 40px 1fr auto; gap: 4px 12px; align-items: center; padding: 10px 12px; border-radius: 12px; background: var(--ot-inset); border: 1px solid var(--ot-line); }
.otb-row:hover { border-color: var(--ot-line-strong); }
.otb-rank { font-variant-numeric: tabular-nums; color: var(--ot-muted); font-weight: 700; text-align: right; }
.otb-main { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.otb-name { font-weight: 650; display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.otb-pos { font-size: 12px; font-weight: 800; padding: 1px 7px; border-radius: 6px; background: var(--ot-line); color: var(--ot-text); }
.otb-pos-QB { background: var(--ot-pos-qb); color: var(--ot-bg); } .otb-pos-RB { background: var(--ot-pos-rb); color: var(--ot-bg); } .otb-pos-WR { background: var(--ot-pos-wr); color: var(--ot-bg); }
.otb-pos-TE { background: var(--ot-accent); color: var(--ot-bg); } .otb-pos-K { background: var(--ot-pos-k); color: var(--ot-bg); } .otb-pos-DEF { background: var(--ot-pos-def); color: var(--ot-bg); }
.otb-team { color: var(--ot-muted); font-size: 13px; font-weight: 500; }
.otb-facts { display: flex; flex-wrap: wrap; gap: 4px 14px; color: var(--ot-text-2); font-size: 13px; font-variant-numeric: tabular-nums; }
.otb-badges { display: flex; flex-wrap: wrap; gap: 6px; }
.otb-badges:empty { display: none; }
.otb-badge { font-size: 12px; font-weight: 700; padding: 2px 8px; border-radius: 999px; border: 1px solid currentColor; }
.otb-sleeper, .otb-rise { color: var(--ot-pos-rb); background: var(--ot-good-bg); }
.otb-overvalued, .otb-fall { color: var(--ot-bad); background: var(--ot-bad-bg); }
.otb-tag-target { color: var(--ot-accent); background: var(--ot-accent-bg); }
.otb-tag-avoid { color: var(--ot-bad); background: var(--ot-bad-bg); }
.otb-tag-sleeper { color: var(--ot-pos-teal); background: var(--ot-good-bg); }
.otb-tag-watch { color: var(--ot-pos-k); background: var(--ot-raised); }
.otb-note { color: var(--ot-text-2); font-size: 13px; font-style: italic; overflow-wrap: anywhere; }
.otb-edit { min-height: 44px; min-width: 64px; padding: 0 12px; border-radius: 10px; border: 1px solid var(--ot-accent-line); background: transparent; color: var(--ot-accent); font: inherit; font-weight: 600; cursor: pointer; }
.otb-edit:hover, .otb-edit[aria-expanded="true"] { background: var(--ot-accent-bg); }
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
.otb-editor-buttons button:disabled { opacity: .6; cursor: wait; }
.otb-empty { color: var(--ot-muted); font-size: 14px; }
.otb-group { margin-top: 14px; }
.otb-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.otb-chip:focus-visible, .otb-edit:focus-visible, .otb-format select:focus-visible, .otb-search input:focus-visible, .otb-editor textarea:focus-visible, .otb-editor button:focus-visible, .otb-tagpick:has(input:focus-visible), .otb-links a:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
@media (prefers-reduced-motion: no-preference) { .otb-row { transition: border-color .15s; } }
@media (max-width: 520px) { .otb-row { grid-template-columns: 30px 1fr; } .otb-edit { grid-column: 2; justify-self: start; } }
`;
