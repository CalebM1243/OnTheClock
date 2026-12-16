/** The prep board's styles, over the stats and league pages' frame and cards. Colour
 * is never the only signal: every badge and tier also says what it is in words. */
export const BOARD_CSS = `
.otb-links { display: flex; gap: 16px; }
.otb-views { flex-wrap: wrap; }
.otb-format { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; padding: 14px; border-radius: 16px; background: linear-gradient(120deg, #1d1a12 0%, #151b26 55%, #12202a 100%); border: 1px solid #3a3020; }
@media (max-width: 640px) { .otb-format { grid-template-columns: 1fr 1fr; } }
.otb-format label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; font-weight: 600; color: #ffd27a; letter-spacing: .02em; text-transform: uppercase; }
.otb-format select { min-height: 44px; padding: 0 10px; border-radius: 10px; border: 1px solid #2a323d; background: #0f1318; color: #eef1f5; font: inherit; font-size: 15px; text-transform: none; letter-spacing: 0; }
.otb-about { margin: 0; color: #a7b1bf; font-size: 14px; }
.otb-section h2 { display: flex; align-items: center; gap: 6px; }
.otb-up h2 { color: #3ddc97; }
.otb-down h2 { color: #ff8a7a; }
.otb-filters { display: flex; flex-wrap: wrap; gap: 12px; align-items: end; justify-content: space-between; margin-bottom: 6px; }
.otb-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.otb-chip { min-height: 44px; min-width: 52px; padding: 0 14px; border-radius: 999px; border: 1px solid #2a323d; background: #0f1318; color: #cfd6df; font: inherit; font-weight: 600; cursor: pointer; }
.otb-chip[aria-pressed="true"] { background: #ffb224; border-color: #ffb224; color: #1a1408; }
.otb-chip.otb-pos-QB[aria-pressed="true"] { background: #ff7b9a; border-color: #ff7b9a; color: #10141a; }
.otb-chip.otb-pos-RB[aria-pressed="true"] { background: #3ddc97; border-color: #3ddc97; color: #10141a; }
.otb-chip.otb-pos-WR[aria-pressed="true"] { background: #5cb8ff; border-color: #5cb8ff; color: #10141a; }
.otb-chip.otb-pos-TE[aria-pressed="true"] { background: #ffb224; border-color: #ffb224; color: #10141a; }
.otb-chip.otb-pos-K[aria-pressed="true"] { background: #c89bff; border-color: #c89bff; color: #10141a; }
.otb-chip.otb-pos-DEF[aria-pressed="true"] { background: #b5c0cc; border-color: #b5c0cc; color: #10141a; }
.otb-search { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: #cfd6df; min-width: 220px; }
.otb-search input { min-height: 44px; padding: 0 12px; border-radius: 10px; border: 1px solid #2a323d; background: #0f1318; color: #eef1f5; font: inherit; }
.otb-count { color: #a7b1bf; font-size: 13px; margin: 6px 0 0 !important; }
.otb-tier { --tier: #ffb224; margin-top: 16px; border-left: 4px solid var(--tier); padding-left: 12px; border-radius: 4px; }
.otb-tier-1 { --tier: #ffb224; } .otb-tier-2 { --tier: #ff7b9a; } .otb-tier-3 { --tier: #5cb8ff; } .otb-tier-4 { --tier: #3ddc97; }
.otb-tier-5 { --tier: #c89bff; } .otb-tier-6 { --tier: #ffd27a; } .otb-tier-7 { --tier: #7fe3e0; } .otb-tier-8 { --tier: #ff9f6b; }
.otb-tier h3, .otb-group h3 { margin: 0 0 6px; display: flex; align-items: baseline; gap: 10px; font-size: 16px; }
.otb-tier-badge { color: var(--tier); font-weight: 800; letter-spacing: .02em; text-transform: uppercase; font-size: 14px; }
.otb-tier-size { color: #a7b1bf; font-weight: 500; font-size: 13px; }
.otb-rows { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.otb-row { display: grid; grid-template-columns: 40px 1fr auto; gap: 4px 12px; align-items: center; padding: 10px 12px; border-radius: 12px; background: #0f1318; border: 1px solid #222a34; }
.otb-row:hover { border-color: #3a4554; }
.otb-rank { font-variant-numeric: tabular-nums; color: #a7b1bf; font-weight: 700; text-align: right; }
.otb-main { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.otb-name { font-weight: 650; display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.otb-pos { font-size: 12px; font-weight: 800; padding: 1px 7px; border-radius: 6px; background: #2a323d; color: #eef1f5; }
.otb-pos-QB { background: #ff7b9a; color: #10141a; } .otb-pos-RB { background: #3ddc97; color: #10141a; } .otb-pos-WR { background: #5cb8ff; color: #10141a; }
.otb-pos-TE { background: #ffb224; color: #10141a; } .otb-pos-K { background: #c89bff; color: #10141a; } .otb-pos-DEF { background: #b5c0cc; color: #10141a; }
.otb-team { color: #a7b1bf; font-size: 13px; font-weight: 500; }
.otb-facts { display: flex; flex-wrap: wrap; gap: 4px 14px; color: #cfd6df; font-size: 13px; font-variant-numeric: tabular-nums; }
.otb-badges { display: flex; flex-wrap: wrap; gap: 6px; }
.otb-badges:empty { display: none; }
.otb-badge { font-size: 12px; font-weight: 700; padding: 2px 8px; border-radius: 999px; border: 1px solid currentColor; }
.otb-sleeper, .otb-rise { color: #3ddc97; background: #0f2a20; }
.otb-overvalued, .otb-fall { color: #ff8a7a; background: #2e1614; }
.otb-tag-target { color: #ffb224; background: #2a2110; }
.otb-tag-avoid { color: #ff8a7a; background: #2e1614; }
.otb-tag-sleeper { color: #7fe3e0; background: #0f2627; }
.otb-tag-watch { color: #c89bff; background: #231a33; }
.otb-note { color: #cfd6df; font-size: 13px; font-style: italic; overflow-wrap: anywhere; }
.otb-edit { min-height: 44px; min-width: 64px; padding: 0 12px; border-radius: 10px; border: 1px solid #5c4512; background: transparent; color: #ffb224; font: inherit; font-weight: 600; cursor: pointer; }
.otb-edit:hover, .otb-edit[aria-expanded="true"] { background: #2a2110; }
.otb-editor { grid-column: 1 / -1; display: flex; flex-direction: column; gap: 8px; padding: 10px 0 2px; border-top: 1px solid #222a34; margin-top: 6px; }
.otb-editor fieldset { border: 0; padding: 0; margin: 0; display: flex; flex-wrap: wrap; gap: 6px; }
.otb-editor legend { font-size: 13px; color: #cfd6df; margin-bottom: 6px; padding: 0; }
.otb-tagpick { display: inline-flex; align-items: center; gap: 6px; min-height: 40px; padding: 0 12px; border-radius: 999px; border: 1px solid #2a323d; cursor: pointer; font-size: 14px; }
.otb-tagpick { position: relative; }
.otb-tagpick input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
.otb-tagpick::before { content: ""; width: 14px; height: 14px; border-radius: 50%; border: 2px solid currentColor; box-sizing: border-box; }
.otb-tagpick:has(input:checked)::before { background: currentColor; box-shadow: inset 0 0 0 2px #0f1318; }
.otb-tagpick.otb-tag-none { color: #cfd6df; }
.otb-tagpick:has(input:checked) { border-color: currentColor; box-shadow: inset 0 0 0 1px currentColor; }
.otb-editor > label { font-size: 13px; color: #cfd6df; }
.otb-editor textarea { border-radius: 10px; border: 1px solid #2a323d; background: #171c23; color: #eef1f5; font: inherit; padding: 8px 10px; resize: vertical; }
.otb-editor-buttons { display: flex; gap: 8px; flex-wrap: wrap; }
.otb-editor-buttons button { min-height: 44px; padding: 0 16px; border-radius: 10px; border: 0; background: #ffb224; color: #1a1408; font: inherit; font-weight: 700; cursor: pointer; }
.otb-editor-buttons .otb-quiet { background: transparent; color: #cfd6df; border: 1px solid #2a323d; font-weight: 600; }
.otb-editor-buttons button:disabled { opacity: .6; cursor: wait; }
.otb-empty { color: #a7b1bf; font-size: 14px; }
.otb-group { margin-top: 14px; }
.otb-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.otb-chip:focus-visible, .otb-edit:focus-visible, .otb-format select:focus-visible, .otb-search input:focus-visible, .otb-editor textarea:focus-visible, .otb-editor button:focus-visible, .otb-tagpick:has(input:focus-visible), .otb-links a:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
@media (prefers-reduced-motion: no-preference) { .otb-row { transition: border-color .15s; } }
@media (max-width: 520px) { .otb-row { grid-template-columns: 30px 1fr; } .otb-edit { grid-column: 2; justify-self: start; } }
`;
