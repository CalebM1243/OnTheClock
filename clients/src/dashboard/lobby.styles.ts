/** The Draft page before a draft: the countdown card and what is under it. The card's fill
 * and shadow are the shared ones (site/base.ts); this places what is in it. */
export const LOBBY_CSS = `
.ots-frame > .otd-setup.otd-lobby { gap: var(--ot-space-3); }
/* How tall the card will be isn't known while its shape waits, so what is under it waits too,
   for four seconds at most (also with less motion: this is a delay, not a movement). */
.otd-lobby:has(> .ots-skel) > .otd-other, .otd-lobby:has(> .ots-skel) ~ :is(.otd-tiles, .ot-sitefoot) { animation: otd-late 1ms 4s both !important; }
@keyframes otd-late { from { visibility: hidden; } to { visibility: visible; } }
.otd-lobby p { margin: 0; }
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
.otd-rows a::after, .otd-rows button::after { content: ""; position: absolute; inset: 0; border-radius: var(--ot-radius-sm); }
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
@media (min-width: 900px) {
  .otd-faces { max-width: 560px; }
  .ots-frame > .otd-setup.otd-lobby { display: grid; max-width: none; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: var(--ot-space-4); }
  .ots-frame > .otd-lobby > :is(p, .otd-espn, .otd-lead, .otd-wide, .ots-skel) { grid-column: 1 / -1; }
  .ots-frame > .otd-lobby > * { grid-column: auto; }
  .ots-frame > .otd-lobby > :is(.otd-who-foot, .otd-privacy) { grid-column: 1 / -1; width: 100%; max-width: 568px; }
  .ots-frame > .otd-lobby > :is(.otd-others, .otd-done) ~ .otd-other { grid-column: 1 / -1; }
  .otd-other .otd-box { max-width: 568px; }
  .otd-lobby .otd-done { padding: var(--ot-space-6); }
  .otd-lead { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.25fr); grid-template-rows: auto 1fr; gap: var(--ot-space-5) 56px; padding: var(--ot-space-6); }
  .otd-lead > .otd-order { grid-area: 1 / 2 / span 2; align-content: center; gap: 5px; }
  .otd-order span { height: 38px; font-size: var(--ot-text-base); }
  .otd-lead-go { align-content: end; justify-content: end; }
  .otd-lead h2, .otd-lobby .otd-done h2 { font-size: var(--ot-text-xl); }
  .otd-lead:not(:has(.otd-order)) { display: flex; gap: var(--ot-space-5); }
  .otd-lead:not(:has(.otd-order)) .otd-follow-league { align-self: flex-start; min-width: 360px; }
}
`;
