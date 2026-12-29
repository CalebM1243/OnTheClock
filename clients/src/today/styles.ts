/** The news page's own styles. */
import { CLUB_LINK_CSS } from "../site/ClubLink";
import { CLUB_LOGO_CSS } from "../teams/logo.styles";

export const TODAY_CSS = `
${CLUB_LOGO_CSS}
${CLUB_LINK_CSS}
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
