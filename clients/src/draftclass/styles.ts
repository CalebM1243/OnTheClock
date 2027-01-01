/** The draft class page's own styles, over the shared site look and the stats page's. */
export const CLASS_CSS = `
.odc-shown { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.odc-controls { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2) var(--ot-space-4); }
.odc-tabs { display: flex; flex: 1 1 18em; gap: var(--ot-space-2); }
.odc-tabs button { flex: 1; min-width: 44px; min-height: 44px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: transparent; color: var(--ot-text-2); font: inherit; cursor: pointer; }
.odc-tabs button[aria-pressed="true"] { background: var(--ot-raised); color: var(--ot-text); font-weight: 650; box-shadow: inset 0 -2px 0 var(--ot-accent-mark); }
.odc-choices { display: flex; flex-wrap: wrap; gap: var(--ot-space-2) var(--ot-space-3); }
.odc-choice { display: flex; align-items: center; gap: var(--ot-space-2); }
.odc-choice select { min-height: 44px; }
.odc-note { margin: 0; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.odc-club h2 { margin: 0 0 var(--ot-space-1); font-size: var(--ot-text-lg); line-height: 1.2; }
.odc-list { list-style: none; margin: 0; padding: 0; display: grid; align-items: start; gap: var(--ot-space-2); grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr)); }
.odc-card { min-width: 0; gap: var(--ot-space-1); padding: var(--ot-space-3); }
.odc-who { display: flex; gap: var(--ot-space-3); align-items: center; line-height: 1.25; }
.odc-who > div { min-width: 0; }
.odc-who h3, .odc-who p, .odc-also, .odc-none { margin: 0; }
.odc-who p, .odc-also { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.odc-who .odc-picked { color: var(--ot-text); font-weight: 600; }
.odc-disc { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 44px; height: 44px; border-radius: 50%; background: var(--ot-raised); font-weight: 650; }
.odc-tests { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--ot-space-2); margin: var(--ot-space-1) 0 0; }
.odc-tests > div { display: flex; flex-wrap: wrap; align-items: baseline; column-gap: var(--ot-space-1); line-height: 1.25; }
.odc-tests dt { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.odc-tests dd { display: contents; margin: 0; }
.odc-tests b { font-variant-numeric: tabular-nums; }
.odc-beat { display: flex; flex-basis: 100%; align-items: center; gap: var(--ot-space-1); color: var(--ot-muted); font-size: var(--ot-text-xs); }
.odc-bar { flex: 1; min-width: 0; height: 4px; border-radius: var(--ot-radius-sm); background: var(--ot-inset); overflow: hidden; }
.odc-bar i { display: block; height: 100%; background: var(--ot-accent-mark); }
@media (forced-colors: active) { .odc-tabs button[aria-pressed="true"] { outline: 2px solid Highlight; outline-offset: -2px; } .odc-bar { height: 6px; border: 1px solid CanvasText; } .odc-bar i { forced-color-adjust: none; background: CanvasText; } }
.odc-none, .odc-credit { color: var(--ot-text-2); }
.odc-alike summary { min-height: 44px; margin-bottom: calc(-1 * var(--ot-space-2)); display: list-item; align-content: center; font-size: var(--ot-text-sm); cursor: pointer; }
.odc-alike ul { list-style: none; margin: 0; padding: 0; }
.odc-alike li { display: flex; flex-direction: column; border-top: 1px solid var(--ot-line); padding: var(--ot-space-2) 0; }
@media (max-width: 640px) {
  .odc-tabs { flex-basis: 100%; }
  .odc-choice span { font-size: var(--ot-text-sm); }
  .odc-note { font-size: var(--ot-text-xs); }
  /* Room for a second man: the title is read out, not drawn, as on the pages whose header
   * names them; the year stands in its own box. With no class to show, it is drawn. */
  .odc-page:not(:has(.odc-unread, .ots-problem)) .ots-title { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .odc-card { padding: var(--ot-space-2) var(--ot-space-3); gap: 2px; }
  .odc-tests { row-gap: var(--ot-space-1); }
}
`;
