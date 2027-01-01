/** The Draft page before a draft: the countdown card and what is under it. The card's fill
 * and shadow are the shared ones (site/base.ts); this places what is in it. */
import { CALENDAR_CSS } from "../site/calendar.styles";

export const LOBBY_CSS = `${CALENDAR_CSS}
.ots-frame > .otd-setup.otd-lobby { gap: var(--ot-space-3); }
/* How tall the card will be isn't known while its shape waits, so what is under it waits too,
   for four seconds at most (also with less motion: this is a delay, not a movement). */
.otd-lobby:has(> .ots-skel) > :is(.otd-other, .otd-who-foot, .otd-privacy), .otd-lobby:has(> .ots-skel) ~ :is(.otd-tiles, .ot-sitefoot) { animation: otd-late 1ms 4s both !important; }
@keyframes otd-late { from { visibility: hidden; } to { visibility: visible; } }
.otd-road-room { min-height: 60vh; }
.otd-lobby p { margin: 0; }
.otd-lobby p.ot-calendar { margin: var(--ot-space-3) 0 0; }
.otd-lead { display: flex; flex-direction: column; gap: var(--ot-space-4); }
.otd-lead h2 { margin: 0; font-size: var(--ot-text-lg); line-height: 1.2; overflow-wrap: anywhere; }
.otd-lobby .otd-count { margin: var(--ot-space-1) 0 var(--ot-space-2); color: var(--ot-text); font: 700 var(--ot-text-display)/1.1 var(--ot-font-head); font-variant-numeric: tabular-nums; }
/* The one bold figure of a page: the size of the live scores. */
.otd-count b { font-size: var(--ot-text-big); line-height: 0.95; letter-spacing: -0.01em; }
@media (min-width: 900px) { .otd-count b { font-size: var(--ot-text-giant); } }
.otd-count small { font-size: var(--ot-text-xl); font-weight: 700; color: var(--ot-text-2); }
.otd-lobby .otd-count[data-kind="clock"], .otd-lobby .otd-count[data-kind="on"], .otd-lobby .otd-count[data-kind="starting"] { color: var(--ot-accent-text); }
.otd-lobby .otd-date { color: var(--ot-text-2); font-size: var(--ot-text-base); }
.otd-order { display: grid; gap: 4px; }
.otd-order span { display: grid; place-items: center; height: 30px; border-radius: var(--ot-radius-sm); background: var(--ot-inset); color: var(--ot-muted); font: 600 var(--ot-text-sm)/1 var(--ot-font-head); font-variant-numeric: tabular-nums; }
.otd-order [data-yours="true"] { background: var(--ot-accent); color: var(--ot-accent-ink); font-weight: 700; }
@media (max-width: 899px) { .otd-order [data-round]:not([data-round="1"]) { display: none; } }
.otd-lead-go { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otd-lobby .otd-spot { color: var(--ot-text-2); font-size: var(--ot-text-base); }
.otd-spot strong { color: var(--ot-text); }
.otd-lobby .otd-espn-how { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otd-taps a { display: inline-block; padding: 12px 0; margin: -8px 0; }
/* An ESPN league's button and its sentence, the way to the draft room, and the live draft that
   takes their place are all as tall. */
.otd-lead-go > .otd-espn, .otd-lobby .otd-espn-now { min-height: 100px; box-sizing: border-box; }
.otd-lead-go > .otd-espn button { flex: 1; }
@media (max-width: 899px) { .otd-lead-go > .otd-espn button { flex-direction: column; gap: 0; } }
.otd-lobby .otd-espn-now { display: grid; align-content: center; }
@media (min-width: 900px) { .otd-lead-go > .otd-espn, .otd-lobby .otd-espn-now { min-height: 87px; } .otd-lobby .otd-espn-how { min-height: 25px; } }
.otd-lobby .otd-espn-now { padding: var(--ot-space-3) var(--ot-space-4); border-radius: var(--ot-radius-md); background: var(--ot-inset); color: var(--ot-text); font-size: var(--ot-text-md); }
.otd-lobby a.otd-follow-league { display: flex; align-items: center; justify-content: center; height: 50px; border-radius: var(--ot-radius-md); background: var(--ot-accent); color: var(--ot-accent-ink); font-weight: 700; text-decoration: none; }
.otd-lobby:has(.otd-espn h2) .otd-follow-league { background: var(--ot-btn); box-shadow: var(--ot-btn-shadow); color: var(--ot-text); border: 1px solid var(--ot-line-strong); }
.otd-lobby .otd-lead-go button.otd-sheet { background: var(--ot-btn); box-shadow: var(--ot-btn-shadow); color: var(--ot-text); border: 1px solid var(--ot-line-strong); }
.otd-lobby button[type="submit"] { background: var(--ot-btn); box-shadow: var(--ot-btn-shadow); color: var(--ot-text); border: 1px solid var(--ot-line-strong); }
.otd-left-head { display: flex; align-items: baseline; justify-content: space-between; gap: var(--ot-space-3); }
.ots-card .otd-left-head h2, .otd-others h2 { margin: 0; font-size: var(--ot-text-lg); }
.otd-left-head a { display: inline-flex; align-items: center; min-height: var(--ot-control); margin: -10px 0; font-size: var(--ot-text-sm); font-weight: 600; }
.otd-rows { list-style: none; margin: var(--ot-space-1) 0 calc(-1 * var(--ot-space-2)); padding: 0; }
.otd-rows li { position: relative; display: flex; align-items: center; gap: var(--ot-space-3); min-height: 52px; padding: var(--ot-space-1) 0; box-sizing: border-box; color: var(--ot-text); font-size: var(--ot-text-base); line-height: 1.35; }
.otd-rows li + li { border-top: 1px solid var(--ot-line); }
.otd-rows li > .ots-icon { flex: none; color: var(--ot-muted); }
.otd-rows li > .otd-mark { color: var(--ot-muted); } .otd-rows li[data-mark="warn"] > .otd-mark { color: var(--ot-warn); } .otd-rows li[data-mark="done"] > .otd-mark { color: var(--ot-good); }
.otd-mark { flex: none; display: inline-flex; }
.otd-rows a, .otd-setup .otd-rows button { flex: 1 1 0; min-width: 0; height: auto; padding: 0; border: 0; border-radius: 0; background: none; box-shadow: none; color: var(--ot-text); font: inherit; font-weight: 600; text-align: left; text-decoration: none; overflow-wrap: anywhere; }
.otd-rows a, .otd-setup .otd-rows button { display: flex; flex-direction: column; align-items: flex-start; justify-content: center; gap: 0; min-height: var(--ot-control); }
.otd-rows li:has(small) { padding: var(--ot-space-2) 0; }
.otd-rows small { display: block; line-height: 1.35; color: var(--ot-muted); font-weight: 400; margin-top: 2px; font-size: var(--ot-text-sm); }
.otd-rows a::after { content: ""; position: absolute; inset: 0; border-radius: var(--ot-radius-sm); }
.otd-rows .ot-cover::after { border-radius: var(--ot-radius-sm); }
.otd-rows li:hover a, .otd-rows li:hover button { text-decoration: underline; }
.otd-rows :is(a, button):focus-visible { outline: none; }
.otd-rows :is(a, button):focus-visible::after { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.otd-espnstart { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otd-espnstart h2 { margin: 0; font-size: var(--ot-text-xl); line-height: 1.2; }
.otd-setup .otd-espnstart p { margin: 0; }
.otd-setup .otd-espnstart-league { color: var(--ot-text-2); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otd-espnstart .otl-start-said:empty { display: none; }
@media (max-width: 899px) { .otd-home:has(.otd-espnstart) .otd-art { display: none; } }
.otd-other .otd-box { padding-top: var(--ot-space-1); }
.otd-other .otd-espn { margin-top: var(--ot-space-4); }
.otd-preseason { display: flex; align-items: center; min-height: 44px; color: var(--ot-link); }
.otd-setup .otd-espn a { display: inline-block; padding: 11px 0; margin: -11px 0; }
.otd-record-top { display: flex; align-items: center; gap: var(--ot-space-4); }
.otd-record-words p { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otd-record-top .otd-record-words .otd-done-says { margin: 0; color: var(--ot-text); font: 700 var(--ot-text-display)/1.1 var(--ot-font-head); }
.otd-grade { flex: none; display: inline-flex; align-items: center; justify-content: center; min-width: 72px; height: 72px; padding: 0 var(--ot-space-2); box-sizing: border-box; border-radius: var(--ot-radius-lg); background: var(--ot-inset); color: var(--ot-text); font: 700 var(--ot-text-display)/1 var(--ot-font-head); }
.otd-grade[data-tone="a"] { color: var(--ot-gain); }
.otd-grade[data-tone="d"] { color: var(--ot-loss); }
.otd-faces { list-style: none; display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: var(--ot-space-1); margin: var(--ot-space-2) 0; padding: 0; text-align: center; }
.otd-faces li { display: flex; flex-direction: column; align-items: center; min-width: 0; }
.otd-faces b { margin-top: var(--ot-space-1); font: 700 var(--ot-text-base)/1.2 var(--ot-font-head); font-variant-numeric: tabular-nums; }
.otd-faces span:last-child { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otd-record .otd-record-note { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otd-every ol { list-style: none; margin: 0; padding: 0; }
.otd-every li { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 60px; }
.otd-every li + li { border-top: 1px solid var(--ot-line); }
.otd-every li > .op-cell { flex: 1; min-width: 0; }
.otd-every b { font-variant-numeric: tabular-nums; }
.otd-done > .otd-turnout { align-self: flex-start; display: inline-flex; align-items: center; min-height: var(--ot-control); }
/* A tablet held upright: the column takes the page's width, and a button keeps a laptop's. */
@media (min-width: 700px) and (max-width: 899px) {
  .ots-frame > .otd-setup.otd-lobby { max-width: none; }
  .otd-lead :is(.otd-follow-league, .otd-sheet), .otd-lead-go > .otd-espn, .otd-done > .ot-btn { align-self: flex-start; width: 100%; max-width: 440px; }
}
/* The record's two parts are one column on a phone: the wrappers draw nothing there. */
.otd-record-part { display: contents; }
@media (min-width: 900px) {
  /* A computer (#1832): two equal columns that everything under the title keeps to. The card
     about the draft stands left with what is left to do beside it; a card that draws the
     league's board, or has nothing beside it, is as wide as both and fills both halves itself.
     Last, the link box's line (left) and the ways on (right), which move up into a free half. */
  .ots-frame > .otd-setup.otd-lobby { display: grid; max-width: none; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); grid-auto-flow: row dense; gap: var(--ot-space-4); }
  .ots-frame > .otd-lobby > * { grid-column: 1 / -1; }
  .ots-frame > .otd-lobby:has(> .otd-left, > .otd-others) > .otd-lead:not(:has(.otd-order)), .ots-frame > .otd-lobby > :is(.otd-other, .otd-summer, .otd-who-foot) { grid-column: 1; }
  .ots-frame > .otd-lobby > :is(.otd-left, .otd-others, .otd-privacy) { grid-column: 2; }
  .ots-frame > .otd-lobby:has(> .otd-left):has(> .otd-others):not(:has(.otl-first)) > .otd-lead:not(:has(.otd-order)) { grid-row: span 2; }
  .ots-frame > .otd-lobby:has(> .otd-lead > .otd-order) > .otd-left, .ots-frame > .otd-lobby:has(> .otd-lead > .otd-order):not(:has(> .otd-left)) > .otd-others { grid-column: 1; }
  .ots-frame > .otd-lobby:has(> .otd-who-foot) > .otd-privacy { grid-row: span 2; align-self: start; }
  .ots-frame > .otd-lobby > .otd-privacy { margin: 0; }
  .ots-frame > .otd-lobby > .otd-who-foot { padding-top: 0; border-top: 0; }
  /* The link box is a second way in: a plain line, closed, not a card. */
  .ots-frame > .otd-lobby > .otd-other { padding: 0; background: none; border: 0; border-radius: 0; box-shadow: none; }
  .otd-lobby > .otd-other > summary { display: flex; align-items: center; min-height: 48px; padding: 0 4px; border-block: 1px solid var(--ot-line); line-height: 1.4; }
  .otd-other .otd-box { max-width: 568px; padding-top: var(--ot-space-3); }
  .otd-lobby .otd-done { padding: var(--ot-space-6); }
  .otd-lead { gap: var(--ot-space-5); padding: var(--ot-space-6); }
  .otd-lead > .otd-order { gap: 5px; }
  .otd-order span { height: 38px; font-size: var(--ot-text-base); }
  .otd-lead h2, .otd-lobby .otd-done h2 { font-size: var(--ot-text-xl); }
  .otd-lead :is(.otd-follow-league, .otd-sheet) { align-self: flex-start; width: 100%; max-width: 440px; }
  /* Beside the list the card is as tall as the list makes it: its button stays at the foot. */
  .otd-lead > .otd-lead-go { margin-top: auto; }
  /* No draft order yet (#3236): "Your first six rounds" and the plan under the card, who goes
     first beside them. The buttons follow the words, so that they don't move when these come. */
  .otd-lead:has(.otd-spot[data-unset]) > .otd-lead-go { margin-top: 0; }
  .otd-lobby:not(:has(> .otd-lead > .otd-order)):has(> .otd-left) :is(.otl-first, .otl-first ~ .otd-plan) { grid-column: 1; }
  .otd-lobby:not(:has(> .otd-lead > .otd-order)):has(> .otd-left) .otl-first ~ .otl-around { grid-column: 2; grid-row: span 2; }
  .otd-lobby > .otd-summer { align-self: start; }
  /* A long list goes on beside the rounds. */
  .otd-lobby:not(:has(> .otd-lead > .otd-order)):has(.otl-first):has(> .otd-left > .otd-rows > li:nth-child(6)) > .otd-left { grid-row: span 2; }
  /* Once played they are taller than what stands beside them, which then goes along. */
  .otd-lobby:not(:has(> .otd-lead > .otd-order)):has(> .otd-left):has(.otl-first-rounds, .otl-ways) .otl-around, .otd-lobby:not(:has(> .otd-lead > .otd-order)):has(.otl-first-rounds, .otl-ways):has(> .otd-left > .otd-rows > li:nth-child(6)) > .otd-left { align-self: start; position: sticky; top: var(--ot-space-4); }
  /* As wide as both: the words left; the board, or else the button, right. */
  .otd-lobby > .otd-lead:has(.otd-order), .otd-lobby:not(:has(> .otd-left, > .otd-others)) > .otd-lead { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); grid-template-rows: auto 1fr; gap: var(--ot-space-5) var(--ot-space-4); }
  .otd-lobby > .otd-lead > .otd-order { grid-area: 1 / 2 / span 2; align-content: center; }
  .otd-lobby > .otd-lead:has(.otd-order) > .otd-lead-go, .otd-lobby:not(:has(> .otd-left, > .otd-others)) > .otd-lead > .otd-lead-go { margin-top: 0; align-content: end; justify-content: end; }
  .otd-lobby:not(:has(> .otd-left, > .otd-others)) > .otd-lead:not(:has(.otd-order)) > .otd-lead-go { grid-area: 1 / 2 / span 2; justify-content: center; }
  /* After the draft, without a kept grade: the words left, the way on right. */
  .otd-done:not(.otd-record):has(> h2) { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); column-gap: var(--ot-space-4); align-items: start; }
  .otd-done:not(.otd-record):has(> h2) > h2 { grid-area: 1 / 1; }
  .otd-done:not(.otd-record):has(> h2) > .otd-done-says { grid-area: 2 / 1 / span 2; }
  .otd-lobby .otd-done:not(.otd-record):has(> h2) > .otd-done-says { margin: 0; }
  .otd-done:not(.otd-record):has(> h2) > .ot-btn { grid-area: 1 / 2 / span 2; justify-self: start; }
  .otd-done:not(.otd-record):has(> h2) > .otd-turnout { grid-area: 3 / 2; }
  .otd-record > .ot-btn { justify-self: start; }
  /* With the grade: what came of it and the button left, the picks right. */
  .otd-done.otd-record { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); grid-auto-flow: row dense; gap: var(--ot-space-4); align-items: start; }
  .otd-record > * { grid-column: 1; }
  .otd-record > .otd-record-part { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
  .otd-record > .otd-record-part[data-side] { grid-column: 2; }
  .otd-record:not(:has([data-side])) { display: flex; }
  .otd-faces { margin: 0; }
}
`;
