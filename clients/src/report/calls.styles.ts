/** "Did we call it?" (Called.tsx), in the colors and sizes of the panel it stands in. */
export const CALLED_CSS = `
.otr-called { display: flex; flex-direction: column; gap: 12px; min-width: 0; padding: 16px; border-radius: var(--ot-radius-lg, 14px); background: var(--raised); box-shadow: var(--card-shadow, none); }
.otr-called .otc-report-head { padding: 0; }
.otr-called-big { margin: 0; max-width: 32em; font-family: var(--ot-font-head, inherit); font-size: var(--ot-text-xl); font-weight: 700; line-height: 1.15; text-wrap: balance; overflow-wrap: anywhere; }
.otr-called-rounds { margin: 0; max-width: 640px; }
.otr-called-rounds figcaption { display: flex; flex-wrap: wrap; gap: 4px 16px; padding-bottom: 8px; font-size: var(--ot-text-sm); color: var(--soft); }
.otr-called-key::before { content: ""; display: inline-block; width: 14px; height: 0; margin-right: 6px; vertical-align: middle; border-top: 3px solid var(--text); }
.otr-called-key[data-ours]::before { height: 12px; border: 0; background: var(--accent); }
.otr-called-rounds ol { list-style: none; margin: 0; padding: 0; display: flex; gap: 4px; }
.otr-called-rounds li { flex: 1 1 0; min-width: 0; text-align: center; font-size: min(var(--ot-text-xs), 3.4vw); color: var(--muted); }
.otr-called-bar { position: relative; display: block; height: 56px; margin-bottom: 4px; border-radius: var(--ot-radius-sm, 6px); background: var(--chip); overflow: hidden; }
.otr-called-bar i { position: absolute; inset: auto 0 0; background: var(--accent); }
.otr-called-bar b { position: absolute; left: 0; right: 0; height: 3px; margin-bottom: -1px; background: var(--text); }
.otr-called-lists { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr)); gap: 12px 24px; padding: 8px 0; }
@media (forced-colors: active) { .otr-called-bar { border: 1px solid; } .otr-called-bar i { background: Highlight; } .otr-called-bar b { background: CanvasText; } }
`;
