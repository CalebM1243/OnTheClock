/** The rewind page's styles, over the stats and league pages' frame, cards and forms. */
export const REWIND_CSS = `
.otw-start { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-5); align-items: center; } .otw-start > p { margin: 0; color: var(--ot-text-2); }
.otw-form { display: flex; flex-direction: column; align-items: flex-start; gap: var(--ot-space-3); margin: 0; } .otw-form label { width: 100%; max-width: 420px; }
@media (min-width: 760px) { .otw-start:has(.otw-art) { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); padding: var(--ot-space-6); } }
/* The drawing: your picks and the advice's in two columns, brighter where they part. */
.otw-art { display: grid; grid-template-columns: 1fr 1fr; gap: 6px 10px; } .otw-art b { font: 700 var(--ot-text-md)/1 var(--ot-font-head); color: var(--ot-text-2); text-align: center; padding-bottom: 4px; }
.otw-art i { display: grid; place-items: center; height: 38px; border-radius: var(--ot-radius-md); background: color-mix(in srgb, var(--pos) var(--ot-pos-tint), var(--ot-pos-ground)); color: var(--pos); font: 700 var(--ot-text-md)/1 var(--ot-font-head); } .otw-art i[data-same="true"] { background: var(--ot-inset); color: var(--ot-muted); }
.otw-drafts { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-2); } @media (min-width: 760px) { .otw-drafts { grid-template-columns: 1fr 1fr; } }
.otw-draft { width: 100%; min-height: 64px; display: grid; grid-template-columns: 48px minmax(0, 1fr); align-content: center; gap: 2px var(--ot-space-3); padding: var(--ot-space-2) var(--ot-space-3); border-radius: var(--ot-radius-md); border: 0; background: var(--ot-inset); color: var(--ot-text); font: inherit; text-align: left; cursor: pointer; }
.otw-draft b { grid-row: 1 / span 2; display: grid; place-items: center; height: 48px; border-radius: var(--ot-radius-md); background: var(--ot-raised); font: 700 var(--ot-text-lg)/1 var(--ot-font-head); color: var(--ot-text-2); } .otw-draft strong { overflow-wrap: anywhere; }
.otw-draft:hover:not(:disabled) { background: var(--ot-raised); }
.otw-draft span { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otw-draft:disabled { cursor: not-allowed; opacity: .7; }
.otw-draft:focus-visible, .otw-back:focus-visible, .otw-lineups button:focus-visible, .otw-bar:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otw-why { margin: 0 0 var(--ot-space-2) var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otw-back { align-self: flex-start; min-height: 44px; padding: 0 var(--ot-space-3); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line); background: transparent; color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-sm); cursor: pointer; }
.ots-card h2.otw-kicker { margin: 0 0 var(--ot-space-3); font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); color: var(--ot-text); }
.otw-lineups { display: flex; flex-wrap: wrap; margin: 0 0 var(--ot-space-4); }
.otw-lineups button { min-width: 0; font-size: var(--ot-text-sm); white-space: normal; }
.otw-headline { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px var(--ot-space-3); margin: 0 0 var(--ot-space-4); color: var(--ot-text-2); }
.otw-big { font: 700 var(--ot-text-hero)/.9 var(--ot-font-head); font-variant-numeric: tabular-nums; color: var(--ot-text); }
.otw-summary { background: linear-gradient(150deg, color-mix(in srgb, var(--ot-accent) 20%, var(--ot-surface)), var(--ot-surface) 58%); box-shadow: var(--ot-lead-shadow); }
.otw-both { display: grid; gap: var(--ot-space-5) var(--ot-space-8); } @media (min-width: 900px) { .otw-both { grid-template-columns: 1fr 1fr; align-items: end; } }
.otw-up .otw-big { color: var(--ot-good); }
.otw-down .otw-big { color: var(--ot-bad); }
.otw-numbers { max-width: 560px; }
.otw-numbers th[scope="row"] { font-weight: 400; color: var(--ot-text-2); }
.otw-numbers th:nth-child(2), .otw-numbers th:nth-child(3) { text-align: right; }
.otw-caption { text-align: left; color: var(--ot-muted); font-size: var(--ot-text-xs); padding-bottom: 6px; caption-side: top; }
.otw-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.otw-strip { min-width: 0; }
.otw-strip-head { margin: 0 0 var(--ot-space-2); display: flex; justify-content: space-between; align-items: baseline; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otw-strip-head .otw-kicker { font-size: var(--ot-text-base); font-weight: 650; color: var(--ot-text); }
.otw-strip-bars { display: flex; align-items: flex-end; height: 72px; border-bottom: 1px solid var(--ot-line-strong); overflow-x: auto; }
.ots-card .otw-bar, .otw-bar { flex: 1 0 24px; min-width: 24px; height: 100%; display: flex; align-items: flex-end; padding: 0 3px; border: 0; background: transparent; cursor: pointer; }
.otw-bar i { display: block; width: 100%; min-height: 3px; border-radius: 2px 2px 0 0; background: var(--ot-accent-mark); }
.otw-bar-same i { background: var(--ot-line-strong); }
.otw-bar:hover, .otw-bar-on { background: var(--ot-surface); }
.otw-strip-read { margin: var(--ot-space-2) 0 0; min-height: 2.6em; color: var(--ot-text-2); font-size: var(--ot-text-xs); line-height: 1.4; }
.otw-fold { margin-top: var(--ot-space-3); }
.otw-fold > summary { color: var(--ot-muted); font-size: var(--ot-text-xs); letter-spacing: .04em; }
.otw-notes { margin: var(--ot-space-2) 0 0; padding-left: 18px; color: var(--ot-muted); font-size: var(--ot-text-base); display: flex; flex-direction: column; gap: 4px; }
.otw-hint { color: var(--ot-muted); font-size: var(--ot-text-base); }
.otw-picks { list-style: none; margin: var(--ot-space-3) 0 0; padding: 0; display: flex; flex-direction: column; }
.otw-pick { padding: var(--ot-space-3) 0; border-bottom: 1px solid var(--ot-line); display: grid; grid-template-columns: 150px 1fr; gap: var(--ot-space-2) var(--ot-space-4); align-items: start; }
.otw-sides { display: grid; gap: var(--ot-space-2) var(--ot-space-5); } @media (min-width: 900px) { .otw-sides { grid-template-columns: 1fr 1fr; } }
.otw-when { margin: 0; display: flex; flex-direction: column; align-items: flex-start; gap: 4px; color: var(--ot-text-2); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otw-tag { padding: 0 8px; border-radius: var(--ot-radius-pill); border: 1px solid var(--ot-line); color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otw-edge { border-color: var(--ot-accent-line); color: var(--ot-accent-text); }
.otw-player { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 4px var(--ot-space-3); align-items: center; }
.otw-who { grid-column: 1 / -1; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otw-pts { text-align: right; font-weight: 650; font-variant-numeric: tabular-nums; color: var(--ot-text); }
@media (max-width: 560px) {
  .otw-pick { grid-template-columns: 1fr; }
  .otw-when { flex-direction: row; align-items: center; flex-wrap: wrap; gap: 4px var(--ot-space-3); }
}
@media (forced-colors: active) { .otw-bar i { forced-color-adjust: none; background: CanvasText; } .otw-bar-same i { background: GrayText; } .otw-art i { border: 1px solid; } }
.otw-best a { display: inline-flex; align-items: center; min-height: var(--ot-control); }
`;
