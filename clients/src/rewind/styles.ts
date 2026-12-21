/** The rewind page's styles, over the stats and league pages' frame, cards and forms. */
export const REWIND_CSS = `
.otw-intro { margin: 0; color: var(--ot-text-2); max-width: 70ch; }
.otw-form { grid-template-columns: 1fr auto; }
@media (max-width: 640px) { .otw-form { grid-template-columns: 1fr; } }
.otw-drafts { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otw-drafts li { border-bottom: 1px solid var(--ot-line); }
.otw-draft { width: 100%; min-height: 56px; display: flex; flex-direction: column; align-items: flex-start; gap: 2px; padding: var(--ot-space-3) var(--ot-space-2); border-radius: var(--ot-radius-md); border: 0; background: transparent; color: var(--ot-text); font: inherit; text-align: left; cursor: pointer; }
.otw-draft:hover:not(:disabled) { background: var(--ot-surface); }
.otw-draft span { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otw-draft:disabled { cursor: not-allowed; opacity: .7; }
.otw-draft:focus-visible, .otw-back:focus-visible, .otw-lineups button:focus-visible, .otw-bar:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otw-why { margin: 0 0 var(--ot-space-2) var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otw-back { align-self: flex-start; min-height: 44px; padding: 0 var(--ot-space-3); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line); background: transparent; color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-sm); cursor: pointer; }
.ots-card { background: transparent; border-radius: var(--ot-radius-md); }
.ots-card h2.otw-kicker, .otw-kicker { margin: 0 0 var(--ot-space-3); font-size: var(--ot-text-xs); font-weight: 700; letter-spacing: .1em; text-transform: uppercase; color: var(--ot-accent); }
.otw-lineups { display: flex; flex-wrap: wrap; margin: 0 0 var(--ot-space-4); }
.otw-lineups button { min-width: 0; font-size: var(--ot-text-sm); }
.otw-headline { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px var(--ot-space-3); margin: 0 0 var(--ot-space-4); color: var(--ot-text-2); }
.otw-big { font-size: 48px; line-height: 1; font-weight: 700; letter-spacing: -0.03em; font-variant-numeric: tabular-nums; color: var(--ot-text); }
.otw-up .otw-big { color: var(--ot-good); }
.otw-down .otw-big { color: var(--ot-bad); }
.otw-numbers { max-width: 560px; }
.otw-numbers th[scope="row"] { font-weight: 400; color: var(--ot-text-2); }
.otw-numbers th:nth-child(2), .otw-numbers th:nth-child(3) { text-align: right; }
.otw-caption { text-align: left; color: var(--ot-muted); font-size: var(--ot-text-xs); padding-bottom: 6px; caption-side: top; }
.otw-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.otw-strip { margin: var(--ot-space-5) 0 0; max-width: 560px; }
.otw-strip-head { margin: 0 0 var(--ot-space-2); display: flex; justify-content: space-between; align-items: baseline; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otw-strip-head .otw-kicker { margin: 0; }
.otw-strip-bars { display: flex; align-items: flex-end; gap: 4px; height: 64px; border-bottom: 1px solid var(--ot-line-strong); }
.otw-bar { position: relative; flex: 1; height: 100%; display: flex; align-items: flex-end; cursor: default; }
.otw-bar i { display: block; width: 100%; min-height: 3px; border-radius: 2px 2px 0 0; background: var(--ot-accent); }
.otw-bar-same i { background: var(--ot-line-strong); }
.otw-bar:hover::after, .otw-bar:focus-visible::after { content: attr(data-tip); position: absolute; bottom: calc(100% + 6px); left: 50%; transform: translateX(-50%); z-index: 2; width: max-content; max-width: 240px; padding: var(--ot-space-2) var(--ot-space-3); border-radius: 6px; background: var(--ot-raised); border: 1px solid var(--ot-line-strong); box-shadow: 0 6px 20px rgba(0,0,0,.45); font-size: var(--ot-text-xs); line-height: 1.4; color: var(--ot-text-2); pointer-events: none; }
.otw-bar:first-child:hover::after, .otw-bar:first-child:focus-visible::after { left: 0; transform: none; }
.otw-bar:last-child:hover::after, .otw-bar:last-child:focus-visible::after { left: auto; right: 0; transform: none; }
.otw-fold { margin-top: var(--ot-space-3); }
.otw-fold > summary { color: var(--ot-muted); font-size: var(--ot-text-xs); letter-spacing: .04em; }
.otw-notes { margin: var(--ot-space-2) 0 0; padding-left: 18px; color: var(--ot-muted); font-size: var(--ot-text-sm); display: flex; flex-direction: column; gap: 4px; }
.otw-hint { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otw-picks { list-style: none; margin: var(--ot-space-3) 0 0; padding: 0; display: flex; flex-direction: column; }
.otw-pick { padding: var(--ot-space-3) 0; border-bottom: 1px solid var(--ot-line); display: grid; grid-template-columns: 150px 1fr; gap: var(--ot-space-2) var(--ot-space-4); align-items: start; }
.otw-sides { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otw-when { margin: 0; display: flex; flex-direction: column; align-items: flex-start; gap: 4px; color: var(--ot-text-2); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otw-tag { padding: 0 8px; border-radius: var(--ot-radius-pill); border: 1px solid var(--ot-line); color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otw-edge { border-color: var(--ot-accent-line); color: var(--ot-accent-text); }
.otw-player { margin: 0; display: grid; grid-template-columns: 6.5em 1fr auto; gap: 0 var(--ot-space-3); align-items: baseline; }
.otw-who { color: var(--ot-muted); font-size: var(--ot-text-xs); text-transform: uppercase; letter-spacing: .06em; }
.otw-pos { grid-column: 2; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otw-pts { grid-column: 3; grid-row: 1; text-align: right; font-variant-numeric: tabular-nums; color: var(--ot-text); }
@media (max-width: 560px) {
  .otw-pick { grid-template-columns: 1fr; }
  .otw-when { flex-direction: row; align-items: center; flex-wrap: wrap; gap: 4px var(--ot-space-3); }
}
@media (max-width: 420px) {
  .otw-player { grid-template-columns: 1fr auto; }
  .otw-who { grid-column: 1 / -1; }
  .otw-pos { grid-column: 1; }
  .otw-pts { grid-column: 2; grid-row: 2; }
  .otw-big { font-size: 40px; }
}
`;
