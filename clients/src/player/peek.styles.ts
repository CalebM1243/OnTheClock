/** The small card at the mouse (#2227). */
export const PEEK_CSS = `
.ot-peek { position: fixed; z-index: 45; width: min(280px, calc(100vw - 16px)); box-sizing: border-box; padding: var(--ot-space-3); border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: var(--ot-surface); color: var(--ot-text); box-shadow: 0 8px 24px rgb(0 0 0 / 0.35); font-size: var(--ot-text-sm); line-height: 1.35; cursor: pointer; overflow-wrap: anywhere; }
.ot-peek p { margin: 6px 0 0; }
.ot-peek-head { display: flex; align-items: center; gap: var(--ot-space-2); }
.ot-peek-head strong { display: block; font-size: var(--ot-text-base); }
.ot-peek-head span, .ot-peek-more { color: var(--ot-muted); }
.ot-peek-games { display: flex; align-items: flex-end; gap: var(--ot-space-2); margin-top: var(--ot-space-2); }
.ot-peek-games span { display: flex; flex-direction: column; align-items: center; justify-content: flex-end; gap: 2px; width: 44px; height: 64px; }
.ot-peek-games i { display: block; width: 18px; border-radius: var(--ot-radius-sm) var(--ot-radius-sm) 0 0; background: var(--ot-accent-mark); }
.ot-peek-games small { color: var(--ot-muted); font-size: var(--ot-text-xs); }
`;
