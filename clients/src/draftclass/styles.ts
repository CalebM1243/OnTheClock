/** The draft class page's own styles, over the shared site look and the stats page's. */
export const CLASS_CSS = `
.odc-tabs { display: flex; gap: var(--ot-space-2); }
.odc-tabs button { flex: 1; min-height: 44px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: transparent; color: var(--ot-text-2); font: inherit; cursor: pointer; }
.odc-tabs button[aria-pressed="true"] { background: var(--ot-raised); color: var(--ot-text); font-weight: 650; box-shadow: inset 0 -2px 0 var(--ot-accent-mark); }
.odc-choices { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); }
.odc-choice { display: flex; align-items: center; gap: var(--ot-space-2); }
.odc-choice select { min-height: 44px; }
.odc-club h2 { margin: var(--ot-space-3) 0; }
.odc-list { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-3); grid-template-columns: repeat(auto-fill, minmax(min(100%, 340px), 1fr)); }
.odc-card { min-width: 0; }
.odc-who { display: flex; gap: var(--ot-space-3); align-items: center; }
.odc-who h3, .odc-who p { margin: 0; }
.odc-who p { color: var(--ot-text-2); }
.odc-picked { font-weight: 600; }
.odc-disc { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 44px; height: 44px; border-radius: 50%; background: var(--ot-raised); font-weight: 650; }
.odc-tests { margin: var(--ot-space-3) 0 0; }
.odc-tests > div { border-top: 1px solid var(--ot-line); padding: var(--ot-space-2) 0; }
.odc-tests dt { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.odc-tests dd { margin: 0; display: flex; flex-direction: column; gap: 2px; }
.odc-bar { display: block; height: 6px; border-radius: var(--ot-radius-sm); background: var(--ot-inset); overflow: hidden; }
.odc-bar i { display: block; height: 100%; background: var(--ot-accent-mark); }
.odc-none, .odc-credit { color: var(--ot-text-2); }
.odc-alike summary { min-height: 44px; display: list-item; padding-top: var(--ot-space-3); cursor: pointer; }
.odc-alike ul { list-style: none; margin: 0; padding: 0; }
.odc-alike li { display: flex; flex-direction: column; border-top: 1px solid var(--ot-line); padding: var(--ot-space-2) 0; }
`;
