/** The weather page's own styles, over the frame and cards. */
import { CLUB_LINK_CSS } from "../site/ClubLink";
import { CLUB_LOGO_CSS } from "../teams/logo.styles";

export const OUTLOOK_CSS = `${CLUB_LINK_CSS}
/* Room for the games, so the foot of the page does not show and then jump away. */
.oto-wait { min-height: 80vh; margin: 0; }
.oto h2 { margin: 0 0 var(--ot-space-3); font: 700 var(--ot-text-title)/1.1 var(--ot-font-head); }
.oto-views { margin-bottom: var(--ot-space-4); } .oto-views button { white-space: normal; min-width: 0; }
.oto-games { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-3); grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr)); }
.oto-games li > * { margin: 0 0 var(--ot-space-1); }
.oto-games h3 { font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.oto-when, .oto-place, .oto-note, .oto-clubs small { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.oto-sky[data-rain="true"] { font-weight: 700; }
.oto-counted { font-size: var(--ot-text-sm); font-weight: 700; }
.oto-clubs { list-style: none; margin: 0; }
.oto-clubs li { display: flex; justify-content: space-between; gap: var(--ot-space-3); min-height: 36px; align-items: center; border-bottom: 1px solid var(--ot-line); }
.oto-clubs li:last-child { border-bottom: 0; }
.oto .ont-logo { display: inline-grid; width: 24px; height: 24px; margin-right: 6px; vertical-align: middle; }
.oto .ont-logo img { width: 18px; height: 18px; }
.oto-note { margin: var(--ot-space-3) 0 0; }
${CLUB_LOGO_CSS}`;
