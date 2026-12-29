import { LAST_GAMES_CSS } from "./last-games.styles";
/** The small card at the mouse (#2227). */
export const PEEK_CSS = `${LAST_GAMES_CSS}
.ot-peek { position: fixed; z-index: 45; width: min(280px, calc(100vw - 16px)); box-sizing: border-box; padding: var(--ot-space-3); border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: var(--ot-surface); color: var(--ot-text); box-shadow: 0 8px 24px rgb(0 0 0 / 0.35); font-size: var(--ot-text-sm); line-height: 1.35; cursor: pointer; overflow-wrap: anywhere; }
.ot-peek p { margin: 6px 0 0; }
.ot-peek-head { display: flex; align-items: center; gap: var(--ot-space-2); }
.ot-peek-head strong { display: block; font-size: var(--ot-text-base); }
.ot-peek-head span, .ot-peek-more { color: var(--ot-muted); }
`;
