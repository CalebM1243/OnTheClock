/** The rewind page's styles, over the stats and league pages' frame, cards and forms. */
export const REWIND_CSS = `
.otw-intro { margin: 0; color: var(--ot-text-2); max-width: 70ch; }
.otw-form { grid-template-columns: 1fr auto; }
@media (max-width: 640px) { .otw-form { grid-template-columns: 1fr; } }
.otw-drafts { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.otw-draft { width: 100%; min-height: 56px; display: flex; flex-direction: column; align-items: flex-start; gap: 4px; padding: 12px 14px; border-radius: 12px; border: 1px solid var(--ot-line); background: var(--ot-inset); color: var(--ot-text); font: inherit; text-align: left; cursor: pointer; }
.otw-draft:hover:not(:disabled) { border-color: var(--ot-accent-line); background: var(--ot-accent-bg); }
.otw-draft span { color: var(--ot-muted); font-size: 14px; }
.otw-draft:disabled { cursor: not-allowed; opacity: .7; }
.otw-draft:focus-visible, .otw-back:focus-visible, .otw-lineups button:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otw-why { margin: 4px 0 0 14px; color: var(--ot-muted); font-size: 13px; }
.otw-back { align-self: flex-start; min-height: 44px; padding: 0 14px; border-radius: 10px; border: 1px solid var(--ot-line); background: transparent; color: var(--ot-accent); font: inherit; cursor: pointer; }
.otw-lineups { display: flex; flex-wrap: wrap; margin: 0 0 14px; }
.otw-lineups button { min-width: 0; font-size: 14px; }
.otw-headline { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; margin: 0 0 14px; color: var(--ot-text-2); }
.otw-big { font-size: 40px; line-height: 1; font-weight: 800; font-variant-numeric: tabular-nums; color: var(--ot-text); }
.otw-up .otw-big { color: var(--ot-good); }
.otw-down .otw-big { color: var(--ot-bad); }
.otw-numbers { max-width: 560px; }
.otw-numbers th[scope="row"] { font-weight: 400; color: var(--ot-text-2); }
.otw-numbers th:nth-child(2), .otw-numbers th:nth-child(3) { text-align: right; }
.otw-caption { text-align: left; color: var(--ot-muted); font-size: 13px; padding-bottom: 6px; caption-side: top; }
.otw-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.otw-notes { margin: 14px 0 0; padding-left: 18px; color: var(--ot-muted); font-size: 14px; display: flex; flex-direction: column; gap: 4px; }
.otw-hint { color: var(--ot-muted); font-size: 14px; }
.otw-picks { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.otw-pick { padding: 12px 14px; border-radius: 12px; background: var(--ot-inset); border: 1px solid var(--ot-line); display: flex; flex-direction: column; gap: 6px; }
.otw-same { border-style: dashed; }
.otw-when { margin: 0; display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; color: var(--ot-muted); font-size: 14px; }
.otw-tag { padding: 2px 8px; border-radius: 999px; border: 1px solid var(--ot-line); color: var(--ot-text-2); font-size: 13px; }
.otw-edge { border-color: var(--ot-accent-line); color: var(--ot-accent-text); }
.otw-player { margin: 0; display: grid; grid-template-columns: 7.5em 1fr auto; gap: 2px 10px; align-items: baseline; }
.otw-who { color: var(--ot-muted); font-size: 13px; }
.otw-pos { grid-column: 2; color: var(--ot-muted); font-size: 13px; }
.otw-pts { grid-column: 3; grid-row: 1; text-align: right; font-variant-numeric: tabular-nums; color: var(--ot-text); }
@media (max-width: 420px) {
  .otw-player { grid-template-columns: 1fr auto; }
  .otw-who { grid-column: 1 / -1; }
  .otw-pos { grid-column: 1; }
  .otw-pts { grid-column: 2; grid-row: 2; }
  .otw-big { font-size: 34px; }
}
`;
