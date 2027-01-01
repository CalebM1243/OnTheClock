/** The dashboard page's own styles: the setup form and the full-screen frame around
 * the panel (the panel's are in ui/styles.ts). It starts with the shared site look
 * (site/base.ts), so every page that includes these styles gets the tokens too. */
import { GOOGLE_CSS } from "../ui/google-button.styles";
import { SITE_CSS } from "../site/base";

export const DASHBOARD_CSS =
  SITE_CSS +
  `
html, body { height: 100%; }
#app { height: 100dvh; display: flex; justify-content: center; }
/* The headline font is narrow, so the panel's one name and one number can be the page's sizes. */
#app { --otc-name: var(--ot-text-display); --otc-key: var(--ot-text-display); --otc-face: 72px; }
#app > .otc { --otc-u: var(--ot-u, 1px); max-width: 880px; overflow-y: auto; }
#app > .otc[data-rails="team"], #app > .otc[data-rails="both"] { max-width: 1440px; }
/* A big monitor (ui/Rails.tsx): the whole width, the board and the teams before the person
   on the left, the advice no wider than reads well, the person's team on the right. */
#app > .otc[data-rails][data-board] { max-width: none; grid-template-columns: minmax(0, 1fr) clamp(520px, 34vw, 700px) 320px; grid-template-areas: "head head head" "clock clock clock" "board main team"; }
.otc-board-col { grid-area: board; display: flex; flex-direction: column; gap: 12px; min-width: 0; min-height: 0; padding-top: 12px; }
.otc-board-part { flex: 3 1 0; display: flex; flex-direction: column; min-height: 0; overflow-y: auto; }
.otc-board-part { container-type: inline-size; }
/* Narrower squares than the tab's, so ten and twelve teams fit where they can. */
.otc-board-part .otp-live .otp-board-grid { --cell: clamp(66px, calc((100cqw - 58px) / var(--teams) - 4px), 95px); }
.otc-board-part .otp-live .otp-face { width: calc(var(--cell) * 0.28); height: calc(var(--cell) * 0.28); }
.otc-board-part > .otp-grid-box { flex: 1 0 200px; min-height: 200px; max-height: none; }
.otc-board-col > .otc-rail-turns { flex: 2 1 0; border-radius: var(--ot-radius-lg); background: var(--raised); box-shadow: var(--card-shadow, none); }
.otc-board-col .otc-turns { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); column-gap: 16px; align-content: start; }
.otc-board-col .otc-turn:first-child { border-top: 1px solid var(--line-soft); padding-top: 8px; }
/* The panel fills a phone's screen: keep its head and sides clear of the notch. */
@media (max-width: 559px) { #app > .otc { padding: env(safe-area-inset-top) env(safe-area-inset-right) 0 env(safe-area-inset-left); } }
@media (min-width: 560px) { #app:has(> .otc) { padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left); box-sizing: border-box; } }
.otd-setup { width: 100%; max-width: 440px; margin: auto; padding: max(32px, env(safe-area-inset-top)) max(22px, env(safe-area-inset-right)) max(32px, env(safe-area-inset-bottom)) max(22px, env(safe-area-inset-left)); box-sizing: border-box; display: flex; flex-direction: column; gap: 18px; }
.ots-frame > .otd-setup { margin: 0; max-width: 560px; padding: var(--ot-space-2) 0 0; }
.otd-setup h1 { margin: 0; font: 700 var(--ot-text-title)/1.1 var(--ot-font-head); display: flex; gap: 10px; align-items: center; }
.otd-setup h1 svg { color: var(--ot-accent-text); }
.otd-setup p { margin: 0 0 6px; color: var(--ot-muted); }
.otd-setup label { display: flex; flex-direction: column; gap: 6px; font-weight: 600; font-size: var(--ot-text-sm); color: var(--ot-text); }
.otd-setup small { font-weight: 400; color: var(--ot-muted); }
.otd-key > button { display: block; width: 100%; margin-top: var(--ot-space-3); }
.otd-setup input { height: 48px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-inset); color: var(--ot-text); padding: 0 14px; font: inherit; }
.otd-setup button:where(:not(.otd-prep *)) { min-height: 50px; border-radius: var(--ot-radius-md); border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
/* The person's own league is the way in: the link box steps back to a second choice. */
.otd-setup:has(.otd-follow-league, .otd-espn h2) button[type="submit"] { background: var(--ot-raised); color: var(--ot-text); border: 1px solid var(--ot-line-strong); }
.otd-who-foot { display: flex; flex-direction: column; gap: var(--ot-space-2); padding-top: var(--ot-space-3); border-top: 1px solid var(--ot-line); }
.otd-espn { display: flex; flex-direction: column; gap: 8px; }
.otd-espn h2 { margin: 0; font-size: var(--ot-text-base); color: var(--ot-text); }
.otd-setup .otd-espn button { padding: 10px 14px; overflow-wrap: anywhere; }
.otd-espn button small { display: block; color: inherit; }
.otd-problem { color: var(--ot-bad); font-size: var(--ot-text-base); }
${GOOGLE_CSS}
.otd-key summary { cursor: pointer; color: var(--ot-muted); font-size: var(--ot-text-sm); min-height: 32px; }
.otd-key label { margin-top: 10px; }
@media (pointer: coarse) { .otd-key summary { min-height: var(--ot-control); line-height: var(--ot-control); } }
.otd-who { color: var(--ot-text) !important; }
.otd-privacy { margin: 8px 0 0; display: flex; flex-direction: column; border-top: 1px solid var(--ot-line); }
.otd-privacy:empty { border-color: transparent; }
.otd-privacy a { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 48px; padding: 0 4px; border-bottom: 1px solid var(--ot-line); color: var(--ot-text-2); font-size: var(--ot-text-base); font-weight: 500; text-decoration: none; }
.otd-privacy a::after { content: "›" / ""; color: var(--ot-faint); font-size: var(--ot-text-lg); line-height: 1; }
.otd-privacy a:hover { color: var(--ot-text); background: var(--ot-raised); }
.otd-setup .otd-link { height: auto; padding: 0; background: none; color: var(--ot-link); font-weight: 600; text-decoration: underline; border-radius: 0; min-height: 24px; }
@media (pointer: coarse) { .otd-setup .otd-who .otd-link { padding: 10px 0; margin: -10px 0; } }
/* A phone on its side: header, clock, tabs and footer would leave the advice a strip
   a few lines high, or none, so the whole page scrolls instead (the panel's short-window
   rule also pins its clock in one compact line here). The panel's styles
   come after these, hence the #app in front. Only the dashboard's own panel: the
   practice page's sits deeper in its own box, and keeps scrolling inside it. */
@media (pointer: coarse) and (max-height: 500px) {
  #app { height: auto; min-height: 100dvh; padding: 0; }
  #app > .otc { height: auto; min-height: 100dvh; overflow: visible; }
  #app > .otc .otc-head { padding-top: 6px; padding-bottom: 6px; }
  #app > .otc .otc-clock { padding-top: 7px; padding-bottom: 7px; }
  #app > .otc .otc-tabs { padding-top: 8px; }
  #app > .otc .otc-main, #app > .otc .otc-body { flex: 1 0 auto; overflow: visible; }
  /* The page scrolls here (not .otc), and the panel's short-window rule pins the clock: keep focus from landing under it. */
  html { scroll-padding-top: 52px; }
}
/* One amber thing on the first screen: the way to choose a league. */
.otd-setup:has(.otd-choose-league) button[type="submit"] { background: var(--ot-raised); color: var(--ot-text); border: 1px solid var(--ot-line-strong); }
.otd-choose-league { display: flex; align-items: center; justify-content: center; height: 50px; border-radius: var(--ot-radius-md); background: var(--ot-accent); color: var(--ot-accent-ink); font-weight: 700; text-decoration: none; }
`;
