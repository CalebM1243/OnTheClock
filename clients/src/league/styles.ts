/** The League page's shared styles (each tab adds its own, see tabs.ts), over the
 * shared site look (site/base.ts). The keeper and cheat sheet pages reuse the form,
 * table and button rules here. */
import { TWO_FROM, WIDE_FROM } from "../site/wide";
import { SIDEWAYS, UPRIGHT } from "../ui/SiteNav";
import { TAP_CSS } from "../player/Tap";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { NEWS_CSS } from "./news.styles";
import { TEAM_CSS } from "./team.styles";

/** A phone: narrow, or a touch screen on its side. */
export const PHONE = "(max-width: 720px), (max-height: 450px) and (pointer: coarse)";

export const LEAGUE_CSS = `
#app { height: auto; display: block; }
.otb-links { display: flex; gap: var(--ot-space-4); }
.otl-form { display: grid; gap: var(--ot-space-3); grid-template-columns: 1fr 1fr auto; align-items: end; }
@media (max-width: 640px) { .otl-form { grid-template-columns: 1fr; } }
.otl-form label, .otl-pick { display: flex; flex-direction: column; gap: var(--ot-space-1); }
/* WebKit otherwise sizes a list to its longest option, past the edge of a phone. */
.otl-pick select { width: 100%; max-width: 100%; contain: paint; }
.otl-form button { min-height: var(--ot-control); padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-accent-edge); background: var(--ot-accent); color: var(--ot-accent-ink); font-weight: 700; }
.otl-form button:hover:not(:disabled) { background: var(--ot-accent-hover); }
.otl-refresh { display: inline-flex; align-items: center; justify-content: center; min-height: 40px; padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-btn); box-shadow: var(--ot-btn-shadow); color: var(--ot-text); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-refresh:hover:not(:disabled) { border-color: var(--ot-muted); }
.otl-since { display: inline-block; white-space: pre-wrap; }
.otl-refresh:disabled { color: var(--ot-muted); border-color: var(--ot-line); }
/* Busy while saving, but still focusable: see hold() in PhoneAlerts.tsx. */
.ots-frame .otl-refresh[aria-disabled="true"] { background: var(--ot-raised); box-shadow: none; border-color: var(--ot-line); color: var(--ot-muted); cursor: not-allowed; }
.ots-frame .otl-watch input[aria-disabled="true"] { cursor: not-allowed; opacity: 0.6; }
.ots-frame h2[tabindex="-1"]:focus { outline: none; }
.otl-age { color: var(--ot-muted); font-size: var(--ot-text-sm); display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2) var(--ot-space-3); }
.otl-age .otl-refresh { margin-left: auto; }
.otl-news { color: var(--ot-muted); font-size: var(--ot-text-sm); grid-column: 1 / -1; }
.ots-card .otl-window { color: var(--ot-accent-text); font-size: var(--ot-text-base); margin: var(--ot-space-2) 0 var(--ot-space-3); }
.ots-frame .otl-table { display: table; width: 100%; margin: 0; border-collapse: collapse; font-size: var(--ot-text-sm); }
.ots-frame .otl-table th, .ots-frame .otl-table td { padding: var(--ot-space-2); white-space: normal; vertical-align: middle; }
.ots-frame .otl-table th:first-child, .ots-frame .otl-table td:first-child { padding-left: 0; }
.ots-frame .otl-table th:not(:first-child), .ots-frame .otl-table td.num { text-align: right; font-variant-numeric: tabular-nums; }
@media (max-width: 480px) {
  .otl-table { font-size: var(--ot-text-sm); }
  .ots-frame .otl-table th, .ots-frame .otl-table td { padding: 6px 4px; overflow-wrap: break-word; }
  /* Words stay whole, apart from a long name in the first column: "anywhere" on every
     cell let a column shrink until "Grade" read one letter per line. Small plain
     headings leave the columns room for that. */
  .ots-frame .otl-table th { letter-spacing: 0; text-transform: none; }
  .ots-frame .otl-table td:first-child { overflow-wrap: anywhere; }
  .ots-frame .otl-table td.num { overflow-wrap: normal; white-space: nowrap; }
  /* A table too wide even so sits in .otl-scroll and keeps every word whole. */
  .ots-frame .otl-scroll { overflow-x: auto; }
  .ots-frame .otl-scroll .otl-table td:first-child { overflow-wrap: break-word; }
}
/* A phone: the tab row stays at the top while the page scrolls under it, on the page's own
   background from edge to edge. A jump to a card stops below it. */
@media ${PHONE} {
  .otl-stick:not([data-loose]) { position: sticky; top: env(safe-area-inset-top, 0px); z-index: 5; background: var(--ot-bg); margin: 0 calc(-1 * var(--ot-space-3)); padding: 0 var(--ot-space-3); }
  .otl-stick[data-stuck] { box-shadow: inset 0 -1px var(--ot-line); }
  .otl-stick[data-stuck] .otl-tabs { border-bottom-color: transparent; }
  /* The strip under the iPhone's clock, when the app is on the Home Screen. */
  .otl-stick[data-stuck]::before { content: ""; position: absolute; left: 0; right: 0; bottom: 100%; height: env(safe-area-inset-top, 0px); background: var(--ot-bg); }
  html:has(.otl-stick:not([data-loose])) { scroll-padding-top: calc(var(--otl-stick-h, 48px) + var(--ot-space-2) + env(safe-area-inset-top, 0px)); }
  /* The tabs are already in that room: focus on one must not scroll the page to clear it. */
  .otl-stick:not([data-loose]) button { scroll-margin-top: calc(-1 * (var(--otl-stick-h, 48px) + var(--ot-space-2) + env(safe-area-inset-top, 0px))); }
}
/* Under a thumb (swipe-tabs.ts, pull-refresh.ts). A sideways drag is ours and a downward one
   the page's, decided by the browser as the finger starts; two fingers still zoom. What is
   carried aside is cut at the page's edge, so the page never scrolls sideways. */
.ots-frame:has(> .otl-stick) { overflow-x: clip; }
@media (pointer: coarse) {
  .ots-frame > .otl-stick ~ :not(footer, .ot-bar), .ots-frame > .otl-under > * { touch-action: pan-y pinch-zoom; }
  /* The browser's own pull-to-reload and swipe-to-go-back would answer the same drags. */
  html:has(.otl-stick) { overscroll-behavior: contain none; }
}
.ots-frame[data-dragging] { user-select: none; -webkit-user-select: none; }
.otl-leaving { position: fixed; inset: 0; z-index: 1; pointer-events: none; }
.otl-pull { position: fixed; z-index: 30; left: 50%; top: calc(env(safe-area-inset-top, 0px) - 44px); width: 40px; height: 40px; margin-left: -20px; box-sizing: border-box; display: grid; place-items: center; border-radius: 50%; border: 1px solid var(--ot-line-strong); background: var(--ot-raised); box-shadow: 0 6px 20px rgb(0 0 0 / 35%); color: var(--ot-accent-mark); opacity: 0; pointer-events: none; }
.otl-pull-ring, .otl-pull-tick { fill: none; stroke: currentColor; stroke-width: 2.5; stroke-linecap: round; stroke-linejoin: round; }
.otl-pull-ring { transform-box: fill-box; transform-origin: center; }
.otl-pull-tick { stroke: var(--ot-good); opacity: 0; }
.otl-pull[data-state="armed"] { background: var(--ot-accent); border-color: var(--ot-accent-edge); color: var(--ot-accent-ink); }
@keyframes otl-turn { to { rotate: 360deg; } }
.otl-pull[data-state="reading"] .otl-pull-ring { animation: otl-turn 0.8s linear infinite; }
.otl-pull[data-state="done"] .otl-pull-ring { opacity: 0; }
.otl-pull[data-state="done"] .otl-pull-tick { opacity: 1; }
@media (forced-colors: active) { .otl-pull { border-color: CanvasText; } }
@media print { .otl-pull, .otl-leaving { display: none; } }
/* The stuck tab row is glass: the page shows through it, blurred, as it passes under. Solid
   where the browser can't blur or the person asks for less see-through. */
/* The score under the stuck tabs once the matchup card is gone (ScorePin.tsx): phones only.
   Out of the flow, so nothing in the page moves when it comes. */
.otl-pin { display: none; }
@media ${PHONE} {
  .otl-pin { display: block; position: fixed; z-index: 4; left: 0; right: 0; top: calc(env(safe-area-inset-top, 0px) + var(--otl-stick-h, 48px)); }
  .otl-pinbar { display: flex; align-items: center; gap: var(--ot-space-2); width: 100%; min-height: 40px; box-sizing: border-box; padding: var(--ot-space-1) var(--ot-space-3); border: 0; border-bottom: 1px solid var(--ot-line); border-radius: 0; background: var(--ot-bg); color: var(--ot-text); font: inherit; font-size: var(--ot-text-sm); text-align: left; cursor: pointer; animation: ot-in var(--ot-fast) ease-out; }
  .ots-frame .otl-pinbar:active { transform: none; }
  .otl-pin-score { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; white-space: nowrap; font-variant-numeric: tabular-nums; }
  .otl-pin-score [data-behind], .otl-pin-to { color: var(--ot-muted); }
  .otl-pin-ours { color: var(--ot-muted); white-space: nowrap; }
  .otl-pin-said { margin-left: auto; font-weight: 600; white-space: nowrap; }
  html:has(.otl-stick:not([data-loose])):has(.otl-pinbar) { scroll-padding-top: calc(var(--otl-stick-h, 48px) + 40px + var(--ot-space-2) + env(safe-area-inset-top, 0px)); }
}
@media (max-width: 340px) { .otl-pinbar .ots-team { display: none; } }
@media (max-width: 300px) { .otl-pin-rest { display: none; } }
@media ${PHONE} {
  @supports ((-webkit-backdrop-filter: blur(1px)) or (backdrop-filter: blur(1px))) {
    .otl-stick[data-stuck], .otl-stick[data-stuck]::before { background: color-mix(in srgb, var(--ot-bg) 72%, transparent); -webkit-backdrop-filter: blur(18px) saturate(1.6); backdrop-filter: blur(18px) saturate(1.6); }
  }
}
@media (prefers-reduced-transparency: reduce), (forced-colors: active) {
  .ots-frame .otl-stick[data-stuck], .ots-frame .otl-stick[data-stuck]::before { background: var(--ot-bg); -webkit-backdrop-filter: none; backdrop-filter: none; }
}
.otl-tabs[data-more="right"] { mask-image: linear-gradient(to right, #000 calc(100% - 48px), transparent); }
.otl-tabs[data-more="left"] { mask-image: linear-gradient(to left, #000 calc(100% - 48px), transparent); }
.otl-tabs[data-more="left right"] { mask-image: linear-gradient(to right, transparent, #000 48px, #000 calc(100% - 48px), transparent); }
/* The first grey card is as tall as the matchup card that takes its place. */
.ots-frame[data-view="week"] .ots-skel-card, :root[data-tab="week"] .otc-first-known .ots-skel-card { min-height: 230px; }
.ots-frame[data-view="lineup"] .ots-skel-card, :root[data-tab="lineup"] .otc-first-known .ots-skel-card { min-height: 285px; }
/* On the days last week's result is told (data-news, theme-init.js), its row has its place. */
.ots-skel-news { display: none; position: absolute; inset: -56px 0 auto; height: 44px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-lg); background: var(--ot-surface); box-sizing: border-box; }
:root[data-news] .ots-frame[data-view="week"] .ots-skel-tab, :root[data-news][data-tab="week"] .otc-first-known .ots-skel-tab { position: relative; margin-top: 56px; }
:root[data-news] .ots-frame[data-view="week"] .ots-skel-news, :root[data-news][data-tab="week"] .otc-first-known .ots-skel-news { display: block; }
/* From 900 px these tabs come in two columns, and so do their grey shapes: a second card
 * (::before its surface, ::after its pulsing rows) stands where the second column will. */
@media (min-width: 900px) {
  .ots-frame[data-view="week"] .ots-skel-tab, :root[data-tab="week"] .otc-first-known .ots-skel-tab { --skel-side: ""; --skel-two: minmax(0, 3fr) minmax(0, 2fr); }
  .ots-frame[data-view="lineup"] .ots-skel-tab, :root[data-tab="lineup"] .otc-first-known .ots-skel-tab { --skel-side: ""; --skel-two: minmax(0, 8fr) minmax(0, 5fr); }
  .ots-frame[data-view="waivers"] .ots-skel-tab, :root[data-tab="waivers"] .otc-first-known .ots-skel-tab { --skel-side: ""; --skel-two: minmax(0, 3fr) minmax(0, 2fr); --skel-first: 1; --skel-beside: 1 / span 2; }
  .ots-frame[data-view="odds"] .ots-skel-tab { --skel-side: ""; --skel-two: minmax(0, 3fr) minmax(0, 2fr); }
  .ots-frame[data-view="week-recap"] .ots-skel-tab { --skel-side: ""; --skel-two: minmax(0, 3fr) minmax(0, 2fr); --skel-first: 1; --skel-beside: 1 / span 2; margin-top: 60px; }
  .ots-skel-tab { display: grid; grid-template-columns: var(--skel-two, minmax(0, 1fr)); column-gap: var(--ot-space-4); }
  .ots-skel-tab > .ots-skel-card { grid-row: 1; grid-column: var(--skel-first, 1 / -1); }
  .ots-frame[data-view="week"] .ots-skel-card, :root[data-tab="week"] .otc-first-known .ots-skel-card { min-height: 272px; }
  .ots-frame[data-view="waivers"] .ots-skel-card, :root[data-tab="waivers"] .otc-first-known .ots-skel-card { min-height: 320px; }
  .ots-skel-tab > .ots-skel-rows { grid-row: 2; grid-column: 1; }
  .ots-skel-tab::before, .ots-skel-tab::after { content: var(--skel-side); grid-column: 2; grid-row: var(--skel-beside, 2); }
  .ots-skel-tab::before { border: 1px solid var(--ot-line); border-radius: var(--ot-radius-lg); background: var(--ot-surface); }
  .ots-skel-tab::after { z-index: 1; margin: var(--ot-space-4); background: linear-gradient(var(--ot-waiting) 0 0) 0 0 / 45% 12px no-repeat, radial-gradient(circle at 20px 38px, var(--ot-waiting) 19.5px, transparent 20px) 0 0 / 40px 60px no-repeat space, linear-gradient(transparent 32px, var(--ot-waiting) 0 44px, transparent 0) 52px 0 / 50% 60px no-repeat space; animation: ots-skel-pulse 1.6s ease-in-out infinite; }
}
@media (min-width: 900px) and (prefers-reduced-motion: reduce) { .ots-skel-tab::after { animation: none; } }
.otl-bar { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-bar-line { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-3); }
.otl-bar-text { flex: 1 1 9em; display: flex; flex-direction: column; gap: var(--ot-space-1); min-width: 0; }
.otl-bar-text p { margin: 0; line-height: 1.35; overflow-wrap: anywhere; }
.otl-bar-text p strong { margin-right: var(--ot-space-1); font-weight: 650; color: var(--ot-text); }
.otl-bar-text p span { display: inline-block; max-width: 100%; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-bar-line .ot-btn { flex: none; }
.ots-frame .otl-bar-line > .otl-back { align-self: center; margin: 0; }
.otl-bar-line > .otl-back svg { display: none; }
.ots-cardshare-open { align-self: flex-start; margin-top: var(--ot-space-3); }
/* "Copy for the chat" and the Share beside it: as they come on a phone, and from a tablet up the
   size of their words at the card's top right. Words shown to copy by hand go under, full width. */
.otl-tools { display: contents; }
/* A Share and a Copy stand side by side on a phone, as wide as the card. */
@media (max-width: 759.98px) {
  .otl-tools:has(> .ots-cardshare-open) { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); margin-top: var(--ot-space-3); }
  .otl-tools:has(> .ots-cardshare-open) > * { flex: 1 1 auto; margin: 0; }
  .otl-tools > .otl-foot:has(textarea) { flex-basis: 100%; }
}
@media (min-width: 760px) {
  .ots-frame .ots-card:has(.otl-tools) { position: relative; }
  .ots-frame .ots-card:has(.otl-tools button) > h2:first-of-type { padding-right: 20rem; }
  .otl-tools { display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: var(--ot-space-2); position: absolute; top: var(--ot-space-3); right: var(--ot-space-4); }
  .otl-tools > .ots-cardshare-open, .otl-tools > .otl-foot { margin: 0; }
  .otl-tools .otl-foot > .ot-btn { align-self: flex-end; }
  .otl-tools:has(textarea) { position: static; }
  .otl-tools:has(textarea) > .otl-foot { flex: 1 0 100%; }
}
.otl-bar-note { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-base); }
.otl-headpick, .otl-back-title { display: none; }
@media (max-width: 720px) {
  .ots-frame:has(.otl-headpick) { position: relative; }
  .ots-frame .otl-headpick { display: inline-flex; align-items: center; gap: var(--ot-space-1); position: absolute; top: var(--ot-space-5); right: var(--ot-space-5); min-height: var(--ot-control); max-width: min(55%, 100% - 4.4 * var(--ot-text-lg) - 70px, 100% - 3.3 * min(var(--ot-text-title), 12vw) - 96px); padding: 0 var(--ot-space-3); border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: var(--ot-raised); color: var(--ot-text); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
  .otl-headpick span::after { content: attr(data-name); }
  .otl-headpick span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .otl-headpick svg { flex: none; transform: rotate(90deg); }
  .otl-bar-text p, .otl-bar-line > .ot-btn { display: none; }
}
@media ${UPRIGHT} {
  /* The chosen tab says the page's name just below: the title is there to be heard, and takes
     no room. A page the tabs don't name has it in the row that leads back. */
  .otl-bar-text > .ots-title { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .otl-bar-line:not(:has(.otl-old-read)) { position: absolute; }
  .otl-bar:not(:has(> .otl-back, > .ots-card:not(dialog), .otl-old-read)) { margin-bottom: calc(-1 * var(--ot-space-4) - var(--ot-space-1)); }
  /* The league's name is the page's own: beside the mark, in the title's letters. */
  .ots-frame .otl-headpick { right: auto; left: calc(var(--ot-space-5) + 26px); max-width: calc(100% - 2 * var(--ot-space-5) - 116px); padding: 0 var(--ot-space-2); border: 0; background: none; box-shadow: none; font: 700 min(var(--ot-text-title), 12vw)/1.2 var(--ot-font-head); }
  .ots-frame .otl-headpick svg { width: 20px; height: 20px; }
  :root:not([data-known]) .ots-header[data-here]:has(~ * .otl-headpick) .ot-brand-name { visibility: hidden; }
  .otl-back-to { display: none; }
  .ots-frame .otl-back { max-width: 100%; }
  .ots-frame .otl-back:has(.otl-back-title):hover:not(:disabled) { text-decoration: none; }
  /* "‹ Standings" has just said the page's name: the card's heading starts after it. */
  .otl-again { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  .otl-once::first-letter { text-transform: uppercase; }
  .ots-frame .otl-back .otl-back-title { display: block; min-width: 0; text-align: left; white-space: normal; font: 700 var(--ot-text-title)/1.1 var(--ot-font-head); color: var(--ot-text); overflow-wrap: anywhere; }
}
@media (max-width: 520px) { .otl-bar.otl-bar:not(:has(> .otl-back, > .ots-card:not(dialog), .otl-old-read)) { margin-bottom: calc(-1 * var(--ot-space-3) - var(--ot-space-1)); } }
@media (max-width: 520px) { .ots-frame .otl-headpick { top: var(--ot-space-3); left: calc(var(--ot-space-3) + 26px); max-width: calc(100% - 2 * var(--ot-space-3) - 116px); } }
/* A phone on its side: the page's name, the league and "Switch league" on one line. */
@media ${SIDEWAYS} {
  /* "Back to More" stands right under the tabs, where "More" leads to the same list. */
  .ots-frame .otl-stick ~ .otl-back { display: none; }
  /* The league's name stays inside the header, which is lower here. */
  .ots-frame .otl-headpick { top: calc(env(safe-area-inset-top, 0px) + 2px); }
  /* "Back to All leagues" keeps its place, at the start of the line. */
  .otl-bar { flex-flow: row wrap; align-items: center; }
  .ots-frame .otl-bar > .otl-back { align-self: center; margin-block: 0; }
  .otl-bar > .otl-bar-line { flex: 1 1 0; min-width: 0; }
  .otl-bar > .ots-card { flex: 0 0 100%; min-width: 0; }
  .otl-bar-line { flex-wrap: nowrap; }
  .otl-bar-text { flex: 1 1 0; flex-flow: row wrap; align-items: baseline; gap: 0 var(--ot-space-3); }
  .otl-bar-text > h1 { flex: none; white-space: nowrap; }
  .otl-bar-text > p { flex: 1 1 0; min-width: 0; min-height: 0 !important; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  /* How old an ESPN read is goes under them: beside them it leaves the name no room. */
  .otl-bar-text > .otl-old-read { flex: 0 0 100%; }
}
.otl-chooser { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-find { display: grid; grid-template-columns: 1fr auto; gap: var(--ot-space-3); align-items: end; }
.otl-find label { display: flex; flex-direction: column; gap: var(--ot-space-1); min-width: 0; }
@media (max-width: 480px) { .otl-find { grid-template-columns: 1fr; } }
.otl-chooser .ots-status { padding: var(--ot-space-3) 0; }
.otl-paste + .otl-paste { margin-top: calc(-1 * var(--ot-space-3)); }
.otl-paste .otl-find { padding: var(--ot-space-1) 0 var(--ot-space-2); }
.otl-leagues { list-style: none; margin: 0; padding: 0; }
.otl-leagues > li + li { border-top: 1px solid var(--ot-line); }
.otl-untaken { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 60px; padding: 10px 0; color: var(--ot-muted); }
.otl-teampick { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.ots-card .otl-teampick :is(h2, h3, p) { margin: 0; }
.ots-frame .otl-leagues button { display: flex; align-items: center; gap: var(--ot-space-3); width: 100%; min-height: 60px; padding: 10px 0; border: 0; border-radius: var(--ot-radius-sm); background: none; color: var(--ot-text); font: inherit; text-align: left; white-space: normal; cursor: pointer; }
.otl-every { margin-bottom: var(--ot-space-3); border-bottom: 1px solid var(--ot-line); }
.ots-frame .otl-leagues button:hover .otl-league-name { text-decoration: underline; }
.ots-frame .otl-leagues button .ots-icon { flex: none; color: var(--ot-muted); }
.ots-frame .otl-leagues button[aria-pressed="true"] .ots-team { box-shadow: 0 0 0 2px var(--ot-surface), 0 0 0 4px var(--ot-accent-mark); }
.ots-frame .otl-leagues button[aria-pressed="true"] .otl-league-name { color: var(--ot-accent-text); }
.ots-card .otl-last-season { margin: var(--ot-space-4) 0 0; font-size: var(--ot-text-sm); color: var(--ot-muted); }
.otl-old-read { display: block; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 400; overflow-wrap: anywhere; }
.otl-league-name { font-weight: 600; max-width: 100%; overflow-wrap: anywhere; }
.otl-league-meta { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-frame .otl-more summary { display: flex; padding: 0; align-items: center; min-height: var(--ot-control); line-height: 1.4; color: var(--ot-muted); }
/* A closed fold at the end of a card: its 44 px tap row is mostly air, so the card's own
   bottom padding is all that is left under the words. */
.ots-card > .otl-more:last-child:not([open]), .otl-chooser > .otl-more:last-child:not([open]) { margin-bottom: calc((var(--ot-control) - 1.4em) / -2); }
.ots-card .otl-more .otl-note { margin-top: 0; }
.ots-card > .otl-note + .ot-btn { margin-top: var(--ot-space-3); }
.otl-sure-fold > summary { gap: 0 var(--ot-space-1); }
.otl-sure { margin: 0 0 var(--ot-space-3); font-size: var(--ot-text-base); color: var(--ot-text-2); font-weight: 600; }
.otl-slow { color: var(--ot-muted); }
.otl-draft-links { display: flex; flex-wrap: wrap; gap: 11px; }
.otl-stale p { color: var(--ot-text-2); }
.ots-status.otl-stale button { border: 1px solid var(--ot-line-strong); background: var(--ot-btn); box-shadow: var(--ot-btn-shadow); color: var(--ot-text); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-none { gap: var(--ot-space-2); } .otl-none p { margin: 0; max-width: 52ch; } .otl-none a { white-space: nowrap; } @media (pointer: coarse) { .otl-none a { display: inline-block; padding: 12px 0; margin: -12px 0; } }
/* A note is a sentence, so it is set in the body size; a note that is a caption beside a title
 * or a figure (a span, or the line that shares its row with "See both lineups" on This week)
 * stays small. */
.ots-card .otl-note { color: var(--ot-muted); font-size: var(--ot-text-base); margin: var(--ot-space-3) 0 0; }
.ots-card :where(span).otl-note, .otl-weekpage .ots-card.otl-match > .otl-note { font-size: var(--ot-text-sm); }
section.otl-over { border-color: var(--ot-bad); border-width: 2px; background: linear-gradient(var(--ot-bad-bg) 0 0) var(--ot-surface); flex: 0 0 auto; }
section.otl-over h2 { margin: 0; color: var(--ot-bad); }
.otl-over > p { margin: var(--ot-space-2) 0 0; }
.otl-over-list { list-style: none; margin: var(--ot-space-3) 0 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-over-row { display: flex; align-items: center; gap: var(--ot-space-3); min-width: 0; }
.otl-over-row .op-lead { margin-right: 0; }
.otl-over-words { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otl-after { margin: var(--ot-space-2) 0 0; font-size: var(--ot-text-lg); }
.otl-overpage { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
.otl-overpage > .otl-lineup.otl-lineup, .otl-overpage > .otl-wv.otl-wv { margin-top: 0; }
.otl-tabs button { flex: 1 1 auto; padding: 0 var(--ot-space-1); }
@media ${WIDE_FROM} { .otl-tabs button { flex: none; padding: 0 var(--ot-space-5); } }
.otl-menu { display: flex; flex-direction: column; gap: var(--ot-space-4); }
.otl-menu-all { display: flex; align-items: center; justify-content: center; min-height: 44px; color: var(--ot-text-2); }
.otl-menu h2 { margin: 0; font-family: var(--ot-font); color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-menu.otl-closed h2 { color: var(--ot-text); font-size: var(--ot-text-xl); }
@media (min-width: 700px) { .otl-closed > .ot-btn { align-self: flex-start; } }
.otl-menu-group { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-menu ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.ots-frame .otl-menu li > button { display: flex; flex-direction: row; align-items: center; gap: var(--ot-space-3); width: 100%; min-height: var(--ot-control); padding: var(--ot-space-2) 0; box-sizing: border-box; border: 0; border-bottom: 1px solid var(--ot-line); border-radius: 0; white-space: normal; background: transparent; color: var(--ot-text); font: inherit; text-align: left; cursor: pointer; }
.ots-frame .otl-menu li:last-child > button { border-bottom: 0; }
.otl-menu-text { display: flex; flex-direction: column; flex: 1 1 auto; min-width: 0; gap: 2px; min-height: calc(1.5 * var(--ot-text-md) + 3 * var(--ot-text-sm) + 2px); justify-content: center; }
.otl-menu-tile { display: inline-flex; align-items: center; justify-content: center; flex: 0 0 auto; width: 40px; height: 40px; border-radius: var(--ot-radius-md); background: var(--ot-inset); color: var(--ot-accent-mark); }
.otl-menu-figure { flex: 0 0 auto; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; line-height: 1; white-space: nowrap; font-variant-numeric: tabular-nums; }
.otl-menu-go { display: inline-flex; flex: 0 0 auto; color: var(--ot-muted); }
.otl-menu-new { animation: ot-in var(--ot-fast) ease-out; }
@media ${TWO_FROM} {
  .otl-menu.otl-menu { gap: var(--ot-space-6); padding: var(--ot-space-5); }
  .otl-menu-now ul { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--ot-space-2); margin: 0 calc(-1 * var(--ot-space-3)); }
  .ots-frame .otl-menu li > button { height: 100%; padding: var(--ot-space-3); border: 0; border-radius: var(--ot-radius-md); }
  .ots-frame .otl-menu li > button:hover { background: var(--ot-raised); }
  .otl-menu-go { display: none; }
  /* As tall with what a page is about as with your figure under the name. */
  .ots-frame .otl-menu li > button { align-items: flex-start; min-height: 7rem; }
  .otl-menu-text { justify-content: flex-start; }
  /* The figure under the name: at the tile's far end it would stand by the next tile's icon. */
  .ots-frame .otl-menu li > button:has(> .otl-menu-figure) { display: grid; grid-template-columns: auto minmax(0, 1fr); align-content: start; align-items: start; gap: var(--ot-space-1) var(--ot-space-3); }
  .otl-menu-tile:has(~ .otl-menu-figure) { grid-row: 1 / 4; }
  .otl-menu-text:has(~ .otl-menu-figure) { display: contents; }
  .otl-menu-figure { grid-area: 2 / 2; font-size: var(--ot-text-title); }
}
.otl-menu-text span { overflow-wrap: anywhere; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-menu-text .otl-menu-yours { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; overflow-wrap: break-word; color: var(--ot-text); font-weight: 600; }
.otl-menu-bar { display: flex; gap: var(--ot-space-2); align-items: center; }
.otl-menu-bar label { flex: 1; min-width: 0; }
.otl-menu-bar input { width: 100%; box-sizing: border-box; }
.otl-menu-note { margin: 0; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otl-menu-note:empty { display: none; }
.otl-menu ul.otl-tiles2 { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(9em, 100%), 1fr)); gap: var(--ot-space-2); margin: 0; }
@media ${TWO_FROM} { .otl-menu ul.otl-tiles2 { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
.otl-tiles2 li { display: flex; flex-direction: column; min-width: 0; }
.ots-frame .otl-menu .otl-tiles2 :is(a, button).otl-tile { display: flex; flex: 1; flex-direction: row; align-items: center; justify-content: flex-start; gap: var(--ot-space-2); box-sizing: border-box; width: 100%; height: auto; min-height: 52px; padding: var(--ot-space-1) var(--ot-space-2); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: none; text-decoration: none; }
.ots-frame .otl-menu .otl-tiles2 :is(a, button).otl-tile[aria-pressed="true"] { border-color: var(--ot-accent-mark); }
.otl-tile-icon { display: inline-flex; flex: none; color: var(--ot-accent-mark); }
.otl-tile-words { display: flex; flex-direction: column; min-width: 0; }
.otl-tile-words strong { font-size: var(--ot-text-sm); font-weight: 600; line-height: 1.2; overflow-wrap: break-word; }
.otl-tile-words .otl-menu-figure { font-size: var(--ot-text-base); }
.ots-frame .otl-menu .otl-tile-move { display: flex; gap: var(--ot-space-1); }
.ots-frame .otl-menu .otl-tile-move button { justify-content: center; min-height: 44px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); font-size: var(--ot-text-sm); }
.ots-frame .otl-menu .otl-tile-move button:disabled { color: var(--ot-muted); cursor: default; }
.ots-frame .otl-back { box-shadow: none; align-self: flex-start; min-height: 44px; margin: calc(-1 * var(--ot-space-1)) 0 calc(-1 * var(--ot-space-1)) -6px; padding: 0 var(--ot-space-2) 0 0; border: 0; background: transparent; color: var(--ot-text-2); gap: var(--ot-space-1); }
.ots-frame .otl-back:hover:not(:disabled) { color: var(--ot-text); text-decoration: underline; text-underline-offset: 3px; }
.otl-week { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-week h2, .otl-week p { margin: 0; }
/* What a player has just scored (gain.tsx): his points and the mark under them, for a few seconds. */
.otl-gain { color: var(--ot-bad); font-weight: 700; font-variant-numeric: tabular-nums; }
.otl-gain[data-up="true"], [data-gain="true"] { color: var(--ot-good); }
[data-gain] { display: inline-block; transition: color 200ms ease-out; }
.otl-odds-line { color: var(--ot-muted); }
.otl-odds-line strong { color: var(--ot-text); font-size: var(--ot-text-base); }
.otl-week-nothing { font-weight: 600; }
.ots-frame .otl-go { margin: var(--ot-space-2) 0 0; }
.ots-frame .otl-go-count { margin: 0 0 var(--ot-space-1); color: var(--ot-muted); font-size: var(--ot-text-base); }
/* On a phone it stays in view once the first row is read (GoLink.tsx), and comes to rest under the last.
   It takes the same room either way, so nothing moves when it starts. */
@media ${PHONE} {
  .otl-go[data-sticking="true"] { position: sticky; z-index: 3; background: var(--ot-surface); }
  .ots-frame .otl-go:not(.otl-send-row *) { bottom: env(safe-area-inset-bottom, 0px); margin-inline: calc(-1 * var(--ot-space-1)); padding: var(--ot-space-2) var(--ot-space-1); }
  .ots-frame.ots-frame .otl-wv-left > .otl-go, .ots-frame.ots-frame .otl-lineup-left > .otl-go { margin-top: 0; }
  :is(.otl-wv-left, .otl-lineup-left) > .otl-go[data-sticking="true"] { background: var(--ot-bg); }
  /* A lead card is tinted, so no flat box suits it: the amber button stands alone there. With a count over it, the box stays. */
  .otl-leadcard > .otl-go[data-sticking="true"]:not(:has(.otl-go-count)):has([data-kind="primary"]) { background: none; }
  :is(.otl-jobs, .otl-swaps) :is(a, button) { scroll-margin-bottom: 72px; }
}
@media (max-height: 450px) and (pointer: coarse) { .otl-go.otl-go:not(.otl-send-row *) { position: static; } }
@media (max-width: 480px) { .otl-go .ot-btn { width: 100%; } }
.otl-missing { display: flex; flex-direction: column; gap: var(--ot-space-2); align-items: flex-start; }
${NEWS_CSS}
${TEAM_CSS}
${PLAYER_PIC_CSS}
${TAP_CSS}.otl-yahoo { margin: var(--ot-space-6) 0 0; color: var(--ot-muted); font-size: var(--ot-text-base); }
.ot-sitefoot-lead { flex: 0 0 100%; grid-column: 1 / -1; margin: 0; text-align: center; }
.ot-sitefoot .otl-yahoo-from:is(:hover, :focus-visible) { text-decoration: underline; }
@media (min-width: 900px) { .otl-chooser > .ot-btn, .otl-chooser .otl-form > .ot-btn, .otl-chooser form > .ot-btn { align-self: flex-start; justify-self: start; } }
`;
