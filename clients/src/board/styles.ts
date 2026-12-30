import { PLAN_TO_CSS } from "./plan/to.styles";

/** The prep board's styles, over the stats and league pages' frame and cards. Colour
 * is never the only signal: every badge and tier also says what it is in words. */
export const BOARD_CSS = `

.otb-views { flex-wrap: wrap; }
/* The views, and the league as one quiet line: beside them, or under them on a phone. Open,
   its form or list has the card and the whole width again. */
.otb-top { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-1) var(--ot-space-4); }
.otb-top > .otb-views { flex: 0 0 auto; }
.otb-top > .ots-league { flex: 1 1 20em; min-width: 0; }
.otb-top > .ots-league:not(:has(.ots-league-line [aria-expanded="true"])) { padding: 0; border-color: transparent; background: none; box-shadow: none; }
.otb-top > .ots-league:has(.ots-league-line [aria-expanded="true"]) { flex-basis: 100%; }
/* What the numbers are: small lines close under the league, side by side where they fit. */
.otb-said { flex: 1 1 100%; display: flex; flex-wrap: wrap; gap: 0 var(--ot-space-4); }
.otb-said:empty { display: none; }
.otb-top .otb-said p { margin: 0 !important; font-size: var(--ot-text-sm); }
.otb-views button { position: relative; }
.otb-news { position: absolute; top: 0; right: 0; min-width: 18px; padding: 0 5px; border-radius: var(--ot-radius-pill); background: var(--ot-accent-bg); color: var(--ot-accent-text); font-weight: 700; font-size: var(--ot-text-xs); line-height: 18px; text-align: center; }
.ot-since.ot-since-line { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: var(--ot-space-2) var(--ot-space-4); padding: var(--ot-space-3) var(--ot-space-4); }
.ot-since.ot-since-line > :is(h2, p, .ot-since-actions) { margin: 0; }
.ot-since.ot-since-line > ul { grid-row: 2; grid-column: 1 / -1; flex-flow: row wrap; gap: var(--ot-space-2) var(--ot-space-6); margin: 0; }
@media (min-width: 900px) { .otb-top .ots-league-line:not(:has([aria-expanded="true"])) > div { flex: 0 1 auto; margin-left: auto; } }

.otb-head { display: flex; align-items: baseline; flex-wrap: wrap; gap: 0 var(--ot-space-3); margin-bottom: 6px; } .otb-head h2, .otb-head p { margin: 0 !important; }
.otb-about { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otb-about p { margin: 0 0 var(--ot-space-2); max-width: 75ch; font-size: var(--ot-text-base); }
.otb-section h2 { display: flex; align-items: center; gap: 6px; }
.otb-up h2 { color: var(--ot-pos-rb); }
.otb-down h2 { color: var(--ot-bad); }
.otb-filters { display: flex; flex-wrap: wrap; gap: 12px; align-items: end; justify-content: space-between; margin-bottom: 6px; }
.otb-search { display: flex; align-items: end; gap: 4px; min-width: 220px; }
.otb-search label { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.otb-close { display: none; width: 44px; height: 44px; flex: 0 0 44px; padding: 0; border: 0; border-radius: var(--ot-radius-md); background: none; color: var(--ot-text-2); font: inherit; cursor: pointer; }
.otb-close:focus-visible { outline: 2px solid var(--ot-link); outline-offset: -2px; }
/* The tier in view, hung at the stuck row's right: on screens with room for it. */
.otb-here { position: absolute; right: 0; top: 100%; padding: 1px 8px; border-radius: 0 0 var(--ot-radius-sm) var(--ot-radius-sm); background: var(--ot-raised); color: var(--ot-text-2); font-size: var(--ot-text-xs); font-weight: 700; pointer-events: none; }
.otb-here:empty { display: none; }
@media (max-width: 389.98px) { .otb-here { display: none; } }
.otb-filters { border-bottom: 1px solid transparent; }
.otb-filters[data-stuck] { border-bottom-color: var(--ot-line); }
.otb-section :is(h3, a, button, input, textarea) { scroll-margin-top: calc(var(--otb-bar-h, 56px) + var(--ot-space-4)); }
.otb-search input { min-height: 44px; padding: 0 12px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: transparent; color: var(--ot-text); font: inherit; }
.otbp-rounds, .otbp-choices, .otbp-found, .otbp-chips { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-2); }
.otbp-rounds { grid-template-columns: repeat(auto-fill, minmax(min(100%, 22em), 1fr)); gap: var(--ot-space-3); align-items: start; }
.otbp-round { display: grid; gap: var(--ot-space-2); align-content: start; min-width: 0; padding: var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); }
.otbp-round[data-folded] { padding-block: 0; }
:is(#app, .ots-frame) .otbp-unfold { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--ot-space-2); min-height: var(--ot-control); padding: var(--ot-space-2) 0; border: 0; background: none; box-shadow: none; color: var(--ot-text); font: inherit; text-align: start; cursor: pointer; }
.otbp-unfold .otbp-add { margin-inline-start: auto; color: var(--ot-link); font-weight: 600; }
.otbp-start { display: grid; gap: var(--ot-space-2); justify-items: start; }
.otbp-start p, .otbp-fill p { margin: 0; }
.otl-first-spot { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); }
.otl-first-spot select { min-height: 44px; }
.otbp-fill { display: grid; gap: var(--ot-space-2); justify-items: start; }
.otbp-filled:empty { margin: 0; }
.otbp-round h3 { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: var(--ot-space-2); margin: 0; font-size: var(--ot-text-md); }
.otbp-pick { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; font-variant-numeric: tabular-nums; }
.otbp-choice { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; }
.otbp-choice[data-first] strong { font-size: var(--ot-text-md); }
.otbp-n { min-width: 1em; color: var(--ot-muted); font-weight: 700; font-variant-numeric: tabular-nums; }
.otbp-who { display: flex; flex: 1 1 0; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
:is(#app, .ots-frame) :is(.otbp-icon, .otbp-chip, .otbp-found button) { border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: transparent; box-shadow: none; color: var(--ot-text); font: inherit; cursor: pointer; }
:is(#app, .ots-frame) .otbp-icon { display: inline-flex; flex: none; align-items: center; justify-content: center; width: var(--ot-control); min-width: 0; min-height: var(--ot-control); padding: 0; }
.otbp-up .ots-icon { transform: rotate(90deg); }
.otbp-add { display: grid; gap: var(--ot-space-2); }
.otbp-chips { grid-template-columns: repeat(auto-fill, minmax(min(100%, 10em), 1fr)); }
:is(#app, .ots-frame) .otbp-chip { display: flex; align-items: center; gap: var(--ot-space-2); width: 100%; min-height: var(--ot-control); padding: var(--ot-space-1) var(--ot-space-2); text-align: left; overflow-wrap: anywhere; }
.otbp-chip > span:not(.op-pic) { flex: 1; min-width: 0; line-height: 1.2; }
:is(#app, .ots-frame) .otbp-more { justify-self: start; min-height: var(--ot-control); padding: 0; border: 0; background: none; box-shadow: none; color: var(--ot-link); font: inherit; font-weight: 600; cursor: pointer; }
.otbp-search { display: grid; gap: var(--ot-space-1); }
:is(#app, .ots-frame) :is(.otbp-note, .otbp-search input) { box-sizing: border-box; width: 100%; min-height: var(--ot-control); }
:is(#app, .ots-frame) .otbp-found button { display: flex; align-items: center; justify-content: flex-start; gap: var(--ot-space-2); width: 100%; min-height: var(--ot-control); text-align: left; }
.otbp-found button > span:not(.op-pic) { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
${PLAN_TO_CSS}
.otb-count { color: var(--ot-muted); font-size: var(--ot-text-sm); margin: 6px 0 0 !important; }
.otb-tier { --tier: var(--ot-accent-mark); margin-top: var(--ot-space-6); }
/* On a phone a tier off the screen is not laid out or painted until it is scrolled near (257 rows froze a phone for over a second after the list showed). Its height is worked out from its rows meanwhile (its heading, and 80 px a row with the gap, the average of real lists: a row is 74 px and up): Safari does not hold the page still when a guess is off, and then a tap lands on what slid under the finger. The tiers above the tier buttons are drawn from the start: a player with much to say has a taller row, and the buttons must not move under a tap. What is drawn of it is cut at its padding, so the padding holds the rows' shadows and the margins take it back. Not on wider screens: they have the speed, and there it would change how letters are smoothed. */
@media (max-width: 759.98px) { .otb-tier { content-visibility: auto; contain-intrinsic-block-size: auto calc(24px + var(--n, 8) * 80px); padding: 2px 12px 22px; margin: calc(var(--ot-space-6) - 2px) -12px -22px; } .otb-tier:has(~ .otb-strip), [data-jumped] > .otb-tier { content-visibility: visible; } }
.otb-tier-2, .otb-strip-tier.otb-tier-2 { --tier: color-mix(in srgb, var(--ot-accent-mark) 86%, var(--ot-other)); } .otb-tier-3, .otb-strip-tier.otb-tier-3 { --tier: color-mix(in srgb, var(--ot-accent-mark) 72%, var(--ot-other)); } .otb-tier-4, .otb-strip-tier.otb-tier-4 { --tier: color-mix(in srgb, var(--ot-accent-mark) 58%, var(--ot-other)); }
.otb-tier-5, .otb-strip-tier.otb-tier-5 { --tier: color-mix(in srgb, var(--ot-accent-mark) 44%, var(--ot-other)); } .otb-tier-6, .otb-strip-tier.otb-tier-6 { --tier: color-mix(in srgb, var(--ot-accent-mark) 30%, var(--ot-other)); } .otb-tier-7, .otb-strip-tier.otb-tier-7 { --tier: color-mix(in srgb, var(--ot-accent-mark) 16%, var(--ot-other)); } .otb-tier-8, .otb-strip-tier.otb-tier-8 { --tier: var(--ot-other); }
.otb-tier-out { --tier: var(--ot-muted); }
.otb-block { margin-top: var(--ot-space-2); }
.otb-tier h3.otb-yourpick { margin: var(--ot-space-3) 0 var(--ot-space-2); padding: var(--ot-space-2) var(--ot-space-3); align-items: baseline; border-left: 4px solid var(--ot-accent-mark); border-radius: var(--ot-radius-sm); background: var(--ot-accent-bg); color: var(--ot-text); font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.otb-yourpick small { color: var(--ot-text-2); font: 500 var(--ot-text-sm)/1.2 var(--ot-font); }
.otb-tier h3, .otb-group h3 { margin: 0 0 var(--ot-space-2); display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--ot-space-3); font-size: var(--ot-text-sm); }
.otb-tier h3:focus { outline: none; } .otb-tier h3:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 4px; border-radius: var(--ot-radius-sm); }
.otb-tier-badge { flex: 0 1 auto; font: 700 var(--ot-text-xl)/1 var(--ot-font-head); color: var(--ot-text); }
.otb-tier-badge::before { content: ""; display: inline-block; width: 6px; height: 19px; margin-right: 10px; border-radius: 2px; background: var(--tier); vertical-align: -1px; }
.otb-tier-size, .otb-tier-drop { color: var(--ot-muted); font-weight: 500; font-size: var(--ot-text-sm); }
.otb-tier-drop { margin-left: auto; font-variant-numeric: tabular-nums; }
.otb-tier-drop:not(:empty)::before { content: "↓" / ""; margin-right: 5px; color: var(--ot-bad); font-weight: 700; }
.otb-rows { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-2); }
.otb-row { display: grid; grid-template-columns: 24px auto minmax(0, 1fr) 76px 44px; gap: 0 10px; align-items: center; min-height: 64px; padding: 8px 4px 8px 8px; box-sizing: border-box; border-radius: var(--ot-radius-md); background: linear-gradient(90deg, color-mix(in srgb, color-mix(in srgb, var(--team) 30%, var(--ot-surface)) var(--ot-team-wash), var(--ot-surface)), var(--ot-surface) 62%); box-shadow: var(--ot-card-shadow); }
.otb-rank { white-space: nowrap; font: 700 var(--ot-text-lg)/1 var(--ot-font-head); font-variant-numeric: tabular-nums; color: var(--ot-text-2); text-align: center; }
.otb-main { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.otb-name { font-weight: 700; font-size: var(--ot-text-base); line-height: 1.2; overflow-wrap: anywhere; }
.otb-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 2px 8px; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otb-team { font-weight: 650; }
@media (max-width: 420px) { .otb-bye { display: none; } }
.otb-num { font-variant-numeric: tabular-nums; color: var(--ot-muted); white-space: nowrap; }
.otb-val { display: flex; flex-direction: column; gap: 6px; text-align: right; }
.otb-row .op-injury { flex: 0 1 auto; white-space: normal; }
.otb-valnum { white-space: nowrap; font: 700 calc(24 * var(--ot-u))/1 var(--ot-font-head); font-variant-numeric: tabular-nums; }
.otb-pricetag { display: flex; flex-direction: column; gap: 4px; text-align: right; }
.otb-pricetag small { min-width: 10ch; white-space: nowrap; font: 500 calc(12 * var(--ot-u))/1.2 var(--ot-font); color: var(--ot-muted); }
.otb-valnum small { display: block; margin-bottom: 3px; font: 500 calc(12 * var(--ot-u))/1 var(--ot-font); color: var(--ot-muted); }
.otb-bar { height: 5px; border-radius: 2px; background: var(--ot-line); overflow: hidden; }
.otb-bar i { display: block; height: 100%; background: var(--tier, var(--ot-accent-mark)); border-radius: 2px; }
.otb-edit { display: grid; place-items: center; width: 44px; height: 44px; padding: 0; border-radius: var(--ot-radius-md); border: 0; background: transparent; color: var(--ot-muted); cursor: pointer; }
.otb-edit:hover, .otb-edit[aria-expanded="true"], .otb-edit[data-noted] { color: var(--ot-accent-text); } @media (hover: hover) and (min-width: 701px) { .otb-edit:hover { background: var(--ot-raised); } }
.otb-tier-top .otb-row { grid-template-columns: 30px auto minmax(0, 1fr) 96px 44px; min-height: 104px; padding: 14px 8px 14px 12px; gap: 0 14px; border-radius: var(--ot-radius-lg); background: linear-gradient(100deg, color-mix(in srgb, color-mix(in srgb, var(--team) 58%, var(--ot-surface)) var(--ot-team-wash), var(--ot-surface)), color-mix(in srgb, color-mix(in srgb, var(--team) 12%, var(--ot-surface)) var(--ot-team-wash), var(--ot-surface)) 78%); }
.otb-tier-top .otb-name { font: 700 var(--ot-text-xl)/1.05 var(--ot-font-head); }
.otb-tier-top .otb-rank { font-size: var(--ot-text-xl); color: var(--ot-text); }
.otb-tier-top .otb-valnum { font-size: var(--ot-text-display); }
.otb-tier-top .otb-num, .otb-tier-top .otb-valnum small, .otb-tier-top .otb-pricetag small { color: var(--ot-text-2); }
/* The choices and the chart share a row, so the list starts no lower for them; the chart takes
   a row of its own where the text is too large to leave it room. */
.otb-chartrow { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-1) var(--ot-space-3); margin: var(--ot-space-1) 0; }
.otb-chartrow:empty { display: none; }
.otb-chartrow .ot-chips { flex: 0 0 auto; margin: 0; }
.otb-chartrow .otb-chip { white-space: nowrap; }
.otb-strip { display: flex; gap: 4px; margin: var(--ot-space-2) 0; }
.otb-chartrow .otb-strip { flex: 1 1 232px; min-width: 0; margin: 0; }
@media (max-width: 700px) { .otb-chartrow + .otb-tier { margin-top: 0; } }
.otb-strip-tier { display: flex; flex-direction: column; flex: 1 1 24px; min-width: 24px; padding: 0; border: 0; background: none; cursor: pointer; border-radius: var(--ot-radius-sm); }
.otb-strip-tier.otb-tier-1 { --tier: var(--ot-accent-mark); } .otb-strip-tier { margin: 0; }
.otb-strip-bars { display: flex; align-items: flex-end; gap: 1px; height: 84px; border-bottom: 2px solid var(--tier); }
.otb-strip-bars i { flex: 1 1 0; min-width: 0; background: var(--tier); border-radius: 2px 2px 0 0; transform-origin: bottom; }
.otb-strip-n { padding: 5px 0 3px; font: 700 calc(15 * var(--ot-u))/1 var(--ot-font-head); color: var(--ot-muted); text-align: center; }
.otb-strip-tier:hover .otb-strip-n { color: var(--ot-text); } .otb-strip-tier:hover { background: var(--ot-surface); }
@media (min-width: 701px) { .otb-filters { position: sticky; top: 0; z-index: 2; padding: 8px 0; background: var(--ot-bg); align-items: center; } .otb-search-label { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); } }
@media (min-width: 760px) { .otb-rows { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
/* Two to a row on an upright tablet: a narrower figure, so the name keeps the room. */
@media (min-width: 760px) and (max-width: 899.98px) { .otb-row { grid-template-columns: 24px auto minmax(0, 1fr) 58px 44px; gap: 0 8px; padding-right: 0; } }
@media (min-width: 900px) { .otb-rows, .otb-loading .ots-skel { gap: 10px; } .otb-strip-bars { height: 48px; } }
@media (min-width: 1600px) { .otb-rows { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
/* Bargains and Movers stand in two halves on a wide screen: each half is one column of rows, or a name gets no room. */
.ots-two .otb-rows { grid-template-columns: minmax(0, 1fr); }
@media (prefers-reduced-motion: no-preference) {
  .otb-strip-bars i { animation: otb-grow .5s cubic-bezier(.2,.7,.2,1) backwards; }
}
@keyframes otb-grow { from { transform: scaleY(0); } }
@media (max-width: 700px) { .otb-row { grid-template-columns: minmax(20px, max-content) auto minmax(0, 1fr) minmax(50px, max-content) 34px; gap: 0 7px; padding: 8px 0 8px 5px; } .otb-edit { width: 44px; margin: 0 0 0 -10px; } .otb-filters { position: sticky; top: 0; z-index: 2; flex-wrap: nowrap; align-items: center; padding: 4px 0 2px; background: var(--ot-bg); } .otb-chips { flex: 1 1 0; } .otb-strip-bars { height: 26px; } .otb-strip { gap: 2px; } .otb-order .otb-chip { flex: 0 0 auto; padding: 0 var(--ot-space-3); border-color: var(--ot-line-strong); } .otb-order .otb-chip:first-child { display: none; } .otb-tier-top .otb-row { grid-template-columns: minmax(20px, max-content) auto minmax(0, 1fr) minmax(64px, max-content) 34px; gap: 0 8px; padding: 12px 0 12px 6px; } .otb-tier-top .otb-name { font-size: var(--ot-text-xl); } .otb-tier-top .otb-valnum { font-size: var(--ot-text-title); } .otb-meta { gap: 2px 5px; margin-right: -7px; font-size: var(--ot-text-xs); } .otb-pts, .otb-avg { display: none; } }
.otb-facts { display: flex; flex-wrap: wrap; gap: 4px 14px; color: var(--ot-text-2); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otb-values { display: inline-block; min-height: 24px; padding: 4px 0; margin: -4px 0; box-sizing: border-box; }
@media (pointer: coarse) { .otb-values { padding: 17px 0 8px; margin: -17px 0 -8px; } }
.otb-gapline { color: var(--ot-text-2); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otb-badges { display: flex; flex-wrap: wrap; gap: 6px; }
.otb-badges:empty { display: none; }
.otb-kept { color: var(--ot-muted); border-color: var(--ot-line-strong); }
.otb-row[data-kept] .otb-name, .otb-row[data-kept] .otb-valnum { color: var(--ot-muted); }
.otb-row[data-kept] .op-pic { filter: grayscale(1); opacity: 0.6; }
.otb-badge { font-size: var(--ot-text-xs); font-weight: 650; padding: 1px 7px; border-radius: var(--ot-radius-pill); border: 1px solid currentColor; }
.otb-sleeper, .otb-rise { color: var(--ot-pos-rb); background: var(--ot-good-bg); }
.otb-overvalued, .otb-fall { color: var(--ot-bad); background: var(--ot-bad-bg); }
.otb-hurt-notice { margin: var(--ot-space-2) 0; padding: var(--ot-space-2) var(--ot-space-3); border-left: 3px solid var(--ot-bad); background: var(--ot-bad-bg); color: var(--ot-text); font-weight: 600; }
.otb-link { background: none; border: 0; padding: 0 var(--ot-space-2); min-height: 44px; min-width: 44px; color: var(--ot-link); text-decoration: underline; cursor: pointer; font: inherit; }
.otb-call { color: var(--ot-accent-text); font-variant-numeric: tabular-nums; }
.otb-calls .otb-link { margin: -12px 0; }
@media (max-width: 700px) { .otb-callword { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); } }
.otb-callmark { flex: none; color: var(--ot-accent-text); font-size: var(--ot-text-xs); }
.otb-tag-target { color: var(--ot-accent-text); background: var(--ot-accent-bg); }
.otb-tag-avoid { color: var(--ot-bad); background: var(--ot-bad-bg); }
.otb-tag-sleeper { color: var(--ot-pos-teal); background: var(--ot-good-bg); }
.otb-tag-watch { color: var(--ot-pos-k); background: var(--ot-raised); }
.otb-note { color: var(--ot-text-2); font-size: var(--ot-text-sm); font-style: italic; overflow-wrap: anywhere; }
.otb-editor { grid-column: 1 / -1; display: flex; flex-direction: column; gap: 8px; padding: 10px 8px 4px; border-top: 1px solid var(--ot-line); margin-top: 6px; }
.otb-editor fieldset { border: 0; padding: 0; margin: 0; display: flex; flex-wrap: wrap; gap: 8px; }
.otb-editor legend { font-size: var(--ot-text-sm); color: var(--ot-text-2); margin-bottom: 6px; padding: 0; }
.otb-editor > label { font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.otb-editor textarea { border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-surface); color: var(--ot-text); font: inherit; padding: 8px 10px; resize: vertical; }
.otb-editor-buttons { display: flex; gap: 8px; flex-wrap: wrap; }
.otb-editor-buttons button { min-height: 44px; padding: 0 16px; border-radius: var(--ot-radius-md); border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
.otb-editor-buttons .otb-quiet { background: transparent; color: var(--ot-text-2); border: 1px solid var(--ot-line); font-weight: 600; }
.otb-editor-buttons button:disabled { opacity: .6; cursor: wait; }
.otb-tagpick { display: inline-flex; align-items: center; gap: 6px; min-height: 44px; box-sizing: border-box; padding: 0 12px; border-radius: var(--ot-radius-pill); border: 1px solid var(--ot-line); cursor: pointer; font-size: var(--ot-text-sm); }
.otb-tagpick { position: relative; }
/* Named in full: a row that opens its player places its fields itself (.ot-taps input). */
.otb-editor .otb-tagpick input[type="radio"] { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
.otb-tagpick::before { content: ""; width: 14px; height: 14px; border-radius: 50%; border: 2px solid currentColor; box-sizing: border-box; }
.otb-tagpick:has(input:checked)::before { background: currentColor; box-shadow: inset 0 0 0 2px var(--ot-bg); }
.otb-tagpick.otb-tag-none { color: var(--ot-text-2); }
.otb-tagpick:has(input:checked) { border-color: currentColor; box-shadow: inset 0 0 0 1px currentColor; }
.otb-file { margin: var(--ot-space-3, 12px) 0; }
.otb-file-input { position: absolute; width: 1px; height: 1px; opacity: 0; pointer-events: none; }
.otb-file-confirm { margin-top: 8px; padding: 10px 12px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); }
.otb-empty { color: var(--ot-muted); font-size: var(--ot-text-base); }
.otb-group { margin-top: 14px; max-width: 52em; }
.otb-group h3 { align-items: center; font: 700 var(--ot-text-xl)/1.1 var(--ot-font-head); }
.otb-group h3::before { content: ""; width: 4px; align-self: stretch; border-radius: 2px; background: var(--ot-accent-mark); }
.otb-nothing { max-width: 34em; padding: var(--ot-space-4); margin-bottom: var(--ot-space-3); border: 1px dashed var(--ot-line-strong); border-radius: var(--ot-radius-md); text-align: center; }
.otb-nothing p { margin: var(--ot-space-2) 0 0; }
.otb-nothing-star svg { width: 32px; height: 32px; fill: var(--ot-accent-mark); }
/* One to a row: an order reads top to bottom. */
.otb-mylist .otb-rows { grid-template-columns: minmax(0, 1fr); }
.otb-under { display: grid; grid-template-columns: 1fr 1fr; gap: 0 var(--ot-space-3); margin-top: var(--ot-space-5); }
.otb-under a { display: flex; align-items: center; min-height: 44px; font-size: var(--ot-text-sm); }
@media (min-width: 900px) { .otb-under { display: flex; flex-wrap: wrap; gap: 0 var(--ot-space-5); } }
/* A laptop: one line a player, so a list is seen whole. The handle leads, the arrows end. */
@media (min-width: 1000px) {
  .otb-group.otb-mylist { max-width: none; }
  .otb-mylist .otb-row.otb-row { grid-template-columns: 44px 28px auto minmax(0, 1fr) 76px 44px 44px 44px 44px; gap: 0 10px; min-height: 56px; padding: 4px 8px; }
  .otb-mylist .otb-moves { display: contents; }
  .otb-mylist .otb-handle { grid-area: 1 / 1; margin: 0; }
  .otb-mylist .otb-rank { grid-area: 1 / 2; }
  .otb-mylist .otb-rank + * { grid-area: 1 / 3; }
  .otb-mylist .otb-main { grid-area: 1 / 4; display: flex; flex-direction: row; flex-wrap: wrap; justify-content: flex-start; align-items: center; gap: 2px var(--ot-space-3); min-width: 0; }
  .otb-mylist .otb-val { grid-area: 1 / 5; }
  .otb-mylist .otc-star { grid-area: 1 / 6; }
  .otb-mylist .otb-edit { grid-area: 1 / 7; }
  .otb-mylist .otb-move:nth-of-type(1) { grid-area: 1 / 8; padding: 0; }
  .otb-mylist .otb-move:nth-of-type(2) { grid-area: 1 / 9; padding: 0; }
}
.otb-moves { grid-column: 1 / -1; display: flex; justify-content: flex-end; gap: 8px; }
.otb-move { min-height: 44px; min-width: 44px; padding: 0 14px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line); background: transparent; color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-lg); cursor: pointer; }
.otb-move[aria-disabled="true"] { color: var(--ot-muted); opacity: .5; cursor: default; }
.otb-move:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otb-handle { position: relative; z-index: 2; display: grid; place-items: center; width: 44px; height: 44px; margin-right: auto; color: var(--ot-muted); font-size: var(--ot-text-xl); cursor: grab; touch-action: none; user-select: none; }
.otb-row[data-dragged] { outline: 2px dashed var(--ot-link); }
.otb-mylist { margin-bottom: var(--ot-space-3); }
/* A phone: the handle under the face and the arrows under the value, beside the tags, not on
   a line of their own. The strip lies over the row, so only its buttons take a tap. */
@media (max-width: 700px) { @container (min-width: 20em) {
  .otb-mylist .otb-main { grid-area: 1 / 3 / 3 / 4; }
  .otb-mylist .otb-moves { grid-area: 2 / 1 / 3 / -1; gap: 4px; margin: 4px 6px 0 0; pointer-events: none; }
  .otb-mylist .otb-moves > * { pointer-events: auto; }
  .otb-mylist .otb-move { width: 44px; padding: 0; }
} }
.otb-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.otb-chip:focus-visible, .otb-edit:focus-visible, .otb-search input:focus-visible, .otb-editor textarea:focus-visible, .otb-editor button:focus-visible, .otb-tagpick:has(input:focus-visible), .otb-links a:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
@media (max-width: 520px) { .otb-views { flex-wrap: nowrap; width: 100%; overflow-x: auto; scrollbar-width: none; } .otb-views::-webkit-scrollbar { display: none; } .otb-views button { flex: 1 0 auto; min-width: 0; padding: 0 4px; font-size: var(--ot-text-sm); white-space: nowrap; } .otb-chips { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; margin: 0 0 0 -2px; padding: 2px 0 2px 2px; } .otb-chips::-webkit-scrollbar { display: none; } .ot-chips.otb-chips { gap: 0; } .ot-chips .otb-chip { flex: 1 0 40px; min-width: 0; padding: 0; border-color: transparent; } .otb-search { position: relative; flex: 0 0 44px; min-width: 0; } .otb-search input { box-sizing: border-box; width: 100%; } :placeholder-shown::-webkit-search-cancel-button { display: none; } .otb-search input:not(:focus):placeholder-shown { padding: 0; color: transparent; cursor: pointer; background-position: center; } .otb-search input:not(:focus):placeholder-shown::placeholder { color: transparent; } .otb-search:focus-within, .otb-search[data-query] { position: absolute; inset: 4px 0 2px; z-index: 1; background: var(--ot-bg); align-items: center; } .otb-search:focus-within .otb-close, .otb-search[data-query] .otb-close { display: block; } .otb-search-label { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; } }
@media (max-width: 400px) { .otb-views button { padding: 0 1px; font-size: var(--ot-text-xs); } }
/* A phone: the first tier's cards give up air, not their size of words, so the second tier is
   seen too; an injury's tag, which often needs a line, goes last. */
@media (max-width: 700px) { .otb-tier-top .otb-row { min-height: 76px; padding-top: 6px; padding-bottom: 6px; } .otb-tier-top .op-pic { --d: 56px; } .otb-tier-top .op-injury { order: 1; } .otb-tier-top + .otb-tier { margin-top: 0; } .otb-top { row-gap: 2px; margin-bottom: calc(-2px - var(--ot-space-2)); } }
/* A phone held sideways: the rows need the room more than the filters do. */
@media (max-height: 480px) { .otb-filters { position: static; } }
.otb-filters[data-loose] { position: static; }
.ot-chips .otb-chip.otb-filterchip { flex: 0 0 auto; padding: 0 var(--ot-space-3); white-space: nowrap; }
/* A common phone (360 px and up) holds every chip with "Filter" whole, without sliding. */
@media (max-width: 430px) { .ot-chips .otb-chip { flex-basis: 34px; } .ot-chips .otb-chip.otb-filterchip { padding: 0 var(--ot-space-1); } }
.ot-chips .otb-chip.otb-filterchip[data-on] { border-color: var(--ot-accent-mark); background: var(--ot-accent-bg); color: var(--ot-text); }
.ot-chips.otb-kind .otb-chip { flex: 0 0 auto; min-width: 72px; }
.otb-chart { max-width: 46em; }
.otb-chart-drop { margin: var(--ot-space-3) 0 0; font-weight: 700; }
.otb-chart-tier { margin-top: var(--ot-space-3); padding: 0 var(--ot-space-2); border-radius: var(--ot-radius-md); background: var(--ot-surface); }
.otb-chart-tier[data-shade="1"] { background: var(--ot-raised); }
.otb-chart-tier h3 { margin: 0; padding-top: var(--ot-space-2); font: 700 var(--ot-text-md)/1.2 var(--ot-font-head); }
.otb-chart-tier ol { list-style: none; margin: 0; padding: 0; }
.otb-chart-row { display: grid; grid-template-columns: minmax(0, 11.5em) minmax(32px, 1fr) minmax(2.2em, auto) minmax(4.2em, auto); align-items: center; gap: 0 var(--ot-space-2); min-height: 32px; font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otb-chart-row[data-kept] { color: var(--ot-muted); }
.otb-chart-who { display: flex; align-items: center; gap: 4px; min-width: 0; white-space: nowrap; }
:is(#app, .ots-frame) .otb-chart-who .ot-tap { flex: 0 1 auto; min-width: 0; overflow: hidden; text-align: left; font: inherit; }
.otb-chart-name { display: block; overflow: hidden; text-overflow: ellipsis; line-height: 1.3; font-weight: 700; }
.otb-chart-club { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otb-chart-star { display: inline-flex; color: var(--ot-accent-text); } .otb-chart-star svg { width: 12px; height: 12px; fill: currentColor; }
.otb-chart-track { position: relative; height: 16px; margin: 0 6px; }
.otb-chart-track::before { content: ""; position: absolute; left: 0; right: 0; top: 7px; border-top: 1px solid var(--ot-line); }
.otb-chart-dot { position: absolute; top: 3px; width: 10px; height: 10px; margin-left: -5px; border-radius: 50%; background: var(--ot-accent-mark); }
.otb-chart-mark { position: absolute; top: 0; width: 2px; height: 16px; margin-left: -1px; background: var(--ot-text-2); }
.otb-chart-amount, .otb-chart-cost { text-align: right; white-space: nowrap; }
.otb-chart-cost { color: var(--ot-muted); }
@media (max-width: 420px) { .otb-chart-row { grid-template-columns: minmax(0, 9em) minmax(28px, 1fr) minmax(2em, auto) minmax(3.9em, auto); gap: 0 6px; } .otb-chart-club { display: none; } }
@media (max-width: 19em) { .otb-chart-row { grid-template-columns: minmax(0, 1fr) auto auto; padding: 4px 0; } .otb-chart-track { grid-area: 2 / 1 / 3 / -1; } }
@media (forced-colors: active) { .otb-chart-dot, .otb-chart-mark { forced-color-adjust: none; background: CanvasText; } .otb-chart-tier { border: 1px solid; } }
.ots-frame .otb-about { margin: 0; } .otb-section { gap: 0; } .otb-section h2 { margin: 0 0 var(--ot-space-1); font-size: var(--ot-text-xl); line-height: 1.1; } .otb-filters { gap: var(--ot-space-2); margin-bottom: 0; } .otb-count { margin: var(--ot-space-1) 0; } .otb-about summary { min-height: 44px; line-height: 44px; padding: 0; }
@media (max-width: 360px) { .otb-tier-top .op-pic { --d: 40px; } .otb-tier-top .otb-name { font-size: var(--ot-text-lg); } .otb-tier-top .otb-valnum { font-size: var(--ot-text-xl); } .otb-row .op-pic { --d: 32px; } .otb-row, .otb-tier-top .otb-row { grid-template-columns: minmax(18px, max-content) auto minmax(0, 1fr) minmax(46px, max-content) 34px; gap: 0 6px; } .otb-name { font-size: var(--ot-text-sm); } .otb-tier h3 { gap: var(--ot-space-2); } .otb-tier-size { white-space: nowrap; } .otb-tier-drop { text-align: right; } }
/* Large text on a phone, or in two columns: the value under the player, not over his pick. */
.otb-rows { container-type: inline-size; }
@container (max-width: 14em) or ((min-width: 700px) and (max-width: 30em)) { .otb-row.otb-row { grid-template-columns: minmax(18px, max-content) auto minmax(0, 1fr) 34px; gap: 4px 6px; } .otb-row > .otb-val { grid-area: 2 / 3; justify-self: start; min-width: 50px; text-align: left; } .otb-row > .otb-edit { grid-area: 1 / 4; } .otb-meta { margin-right: 0; } }
.otb-row .otc-star { width: 44px; height: 44px; border-radius: var(--ot-radius-md); color: var(--ot-muted); }
.otb-row .otc-star[aria-pressed="true"] { color: var(--ot-accent-text); } .otb-row .otc-star[data-failed="true"] { color: var(--ot-bad); }
.otb-row .otc-star:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otb-row .otc-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
/* A phone, or two columns on a tablet: the star has the pencil's column, and the note is written from the player view. */
@media (max-width: 999.98px) { .otb-row .otb-edit { display: none; } }
@media (max-width: 700px) { .otb-row .otc-star { margin: 0 0 0 -10px; } }
/* With the room, both: the star first, in one more column. */
@media (min-width: 1000px) { .otb-row { grid-template-columns: 24px auto minmax(0, 1fr) 76px 44px 44px; } .otb-tier-top .otb-row { grid-template-columns: 30px auto minmax(0, 1fr) 96px 44px 44px; } }
/* Narrower rows (two columns on a small laptop, three on a wide screen): closer columns, so no row grows taller for the second button. */
@media (min-width: 1000px) and (max-width: 1099.98px), (min-width: 1600px) { .otb-row { grid-template-columns: 24px auto minmax(0, 1fr) 56px 36px 36px; gap: 0 6px; } .otb-tier-top .otb-row { grid-template-columns: 30px auto minmax(0, 1fr) 72px 36px 36px; gap: 0 8px; } .otb-row .otc-star, .otb-row .otb-edit { width: 36px; } }
@container (max-width: 14em) or ((min-width: 700px) and (max-width: 30em)) { .otb-row > .otc-star { grid-area: 1 / 4; } }
@media (min-width: 1000px) { @container (max-width: 30em) { .otb-row.otb-row { grid-template-columns: minmax(18px, max-content) auto minmax(0, 1fr) 44px 34px; } .otb-row > .otb-val { grid-area: 2 / 3; } .otb-row > .otb-edit { grid-area: 1 / 5; } } }
@media (forced-colors: active) { .otb-row .otc-star[aria-pressed="true"] { color: Highlight; } }
@media (forced-colors: active) { .otb-bar { border: 1px solid; } .otb-bar i, .otb-strip-bars i { forced-color-adjust: none; background: CanvasText; } }
`;
