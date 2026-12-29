/** The news page's own styles. */
import { CLUB_LINK_CSS } from "../site/ClubLink";
import { CLUB_LOGO_CSS } from "../teams/logo.styles";

export const TODAY_CSS = `
${CLUB_LOGO_CSS}
${CLUB_LINK_CSS}
.ot-news-views { display: flex; flex-wrap: wrap; justify-content: center; gap: var(--ot-space-2); margin-bottom: var(--ot-space-3); }
.ot-news-views a, .ot-news-further a { display: inline-flex; align-items: center; min-height: var(--ot-control); padding: 0 var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); color: var(--ot-text-2); text-decoration: none; }
.ot-news-views a[aria-current] { background: var(--ot-inset); border-color: var(--ot-line-strong); color: var(--ot-text); font-weight: 700; }
@media (forced-colors: active) { .ot-news-views a[aria-current] { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
.ot-news-further { display: flex; flex-wrap: wrap; justify-content: center; gap: var(--ot-space-2); }
.ot-news-picks { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); margin-bottom: var(--ot-space-3); }
.ot-news-mine { display: inline-flex; align-items: center; gap: var(--ot-space-2); min-height: var(--ot-control); }
.ot-news h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-md); }
.ot-news ul { list-style: none; margin: 0; padding: 0; }
.ot-news li { display: flex; align-items: center; gap: var(--ot-space-2); padding: var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); }
.ot-news li:last-child { border-bottom: 0; }
.ot-news-words { flex: 1; min-width: 0; display: flex; flex-direction: column; overflow-wrap: anywhere; }
.ot-news-meta { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ot-news-yours { font-size: var(--ot-text-sm); font-weight: 700; }
`;
