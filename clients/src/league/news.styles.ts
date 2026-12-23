/** The line saying what is new on an open page (what-changed.tsx), in the shared styles. */
export const NEWS_CSS = `
.otl-news { position: sticky; bottom: env(safe-area-inset-bottom, 0px); z-index: 5; }
.otl-news-bar { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); padding: var(--ot-space-3); border-radius: var(--ot-radius-md); border: 2px solid var(--ot-bad); background: var(--ot-raised); }
.otl-news-bar p { margin: 0; flex: 1 1 14rem; font-weight: 700; overflow-wrap: anywhere; }
.otl-news-actions { display: flex; gap: var(--ot-space-2); }
.otl-news-actions .ot-btn { min-height: 44px; min-width: 44px; }
`;
