/** The news page's own styles. */
import { CLUB_LINK_CSS } from "../site/ClubLink";
import { HEADLINE_CSS } from "../ui/Headline";
import { CLUB_LOGO_CSS } from "../teams/logo.styles";

export const TODAY_CSS = `
${CLUB_LOGO_CSS}
${CLUB_LINK_CSS}
${HEADLINE_CSS}
/* The three views look like a segmented control; the kinds under them, nearly always all
   on, stay quiet and say by a check which are. */
.ot-news-views { display: flex; flex-wrap: wrap; width: fit-content; max-width: 100%; box-sizing: border-box; gap: var(--ot-space-2); margin-bottom: var(--ot-space-3); padding: var(--ot-space-1); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: var(--ot-inset); }
.ot-news-views a { display: inline-flex; align-items: center; justify-content: center; min-height: 40px; padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-sm); color: var(--ot-text-2); font-size: var(--ot-text-sm); font-weight: 600; text-align: center; text-decoration: none; }
.ot-news-views a[aria-current] { background: var(--ot-text); color: var(--ot-bg); }
.ot-news-further a { display: inline-flex; align-items: center; min-height: var(--ot-control); padding: 0 var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); color: var(--ot-text-2); text-decoration: none; }
@media (forced-colors: active) { .ot-news-views a[aria-current] { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
.ot-news-further { max-width: none; display: flex; flex-wrap: wrap; justify-content: center; gap: var(--ot-space-2); }
.ot-news-picks { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); margin-bottom: var(--ot-space-3); }
.ot-news-mine { display: inline-flex; align-items: center; gap: var(--ot-space-2); min-height: var(--ot-control); }
.ot-news h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-md); }
.ot-news ul { list-style: none; margin: 0; padding: 0; }
.ot-news li { display: flex; align-items: center; gap: var(--ot-space-2); padding: var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); }
.ot-news li:last-child { border-bottom: 0; }
.ot-news-words { flex: 1; min-width: 0; display: flex; flex-direction: column; overflow-wrap: anywhere; }
.ot-news-meta { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ot-news .ot-news-heads { margin: var(--ot-space-3) 0 0; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.ot-news li:has(.ot-head) { align-items: flex-start; }
.ot-news li:has(.ot-head) > .ot-tap { margin-top: -4px; }
.ot-news-foot { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-1); margin-bottom: var(--ot-space-3); color: var(--ot-muted); font-size: var(--ot-text-sm); text-align: center; }
.ot-news-foot p { margin: 0; }
.ot-news-yours { font-size: var(--ot-text-sm); font-weight: 700; }
`;
