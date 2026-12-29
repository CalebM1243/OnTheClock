/** The "Can't make your draft" page (AwayApp.tsx). */
export const AWAY_CSS = `
.otaw-when p { margin: var(--ot-space-1) 0 0; }
.otaw-when strong { font-size: var(--ot-text-lg); }
.otaw-actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); margin: var(--ot-space-3) 0 0; }
.otaw-note { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otaw-note a { display: inline-block; padding: 14px 0; }
.otaw-list { list-style: none; margin: var(--ot-space-3) 0 0; padding: 0; }
.otaw-list li + li { border-top: 1px solid var(--ot-line); }
.otaw-list label { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 48px; padding: var(--ot-space-1) 0; cursor: pointer; }
.otaw-list input { flex: none; width: 24px; height: 24px; accent-color: var(--ot-accent-mark); }
.otaw-n { flex: none; min-width: 2em; color: var(--ot-muted); font-variant-numeric: tabular-nums; }
.otaw-who { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otaw-who strong { font-weight: 600; }
.otaw-who small { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otaw-list li[data-done] .otaw-who strong, .otaw-list li[data-done] .otaw-n { color: var(--ot-muted); font-weight: 400; text-decoration: line-through; }
.otaw-rounds { list-style: none; margin: var(--ot-space-3) 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(8.5em, 1fr)); gap: var(--ot-space-2) var(--ot-space-4); }
.otaw-rounds span { color: var(--ot-muted); margin-right: var(--ot-space-2); }
`;
