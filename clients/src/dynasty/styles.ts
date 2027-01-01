/** The dynasty trade page's styles, over the stats page's frame and cards. */
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";

export const DYNASTY_CSS = `
#app { height: auto; display: block; }
.ots-card h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-lg); line-height: 1.25; }
.ots-card h3 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-sm); font-weight: 650; color: var(--ot-text-2); }
.ots-head { margin: 0 0 var(--ot-space-4); }
.ots-card h2.ots-head-kicker { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-xs); font-weight: 700; letter-spacing: .1em; text-transform: uppercase; color: var(--ot-muted); }
.ots-headline { margin: 0; font-size: var(--ot-text-xl); line-height: 1.25; font-weight: 650; letter-spacing: -0.01em; text-wrap: balance; max-width: 40ch; }
.ots-head-sub { margin: var(--ot-space-2) 0 0; color: var(--ot-muted); font-size: var(--ot-text-base); }
.ots-fold > summary { color: var(--ot-muted); font-size: var(--ot-text-xs); letter-spacing: .04em; }
.otdy-sides { display: grid; grid-template-columns: 1fr; gap: var(--ot-space-4); }
@media (min-width: 760px) { .otdy-sides { grid-template-columns: 1fr 1fr; } }
.otdy-format { margin-bottom: var(--ot-space-3); }
.otdy-checker { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otdy-side { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
.otdy-items { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otdy-items li { display: grid; grid-template-columns: auto 1fr auto auto; min-height: 60px; align-items: center; gap: var(--ot-space-3); border-bottom: 1px solid var(--ot-line); }
.otdy-items .otdy-pickrow { grid-template-columns: 1fr auto auto; }
.otdy-adders { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.otdy-items strong, .otdy-found strong { color: var(--ot-text); font-variant-numeric: tabular-nums; }
.otdy-items small, .otdy-found small { color: var(--ot-muted); }
.otdy-items button { min-width: 44px; min-height: 44px; border-radius: var(--ot-radius-md); border: 1px solid transparent; background: transparent; color: var(--ot-muted); font: inherit; cursor: pointer; }
.otdy-items button:hover { color: var(--ot-text); border-color: var(--ot-line); }
.otdy-search label, .otdy-pick label, .otdy-filters label { display: flex; flex-direction: column; gap: 4px; font-size: var(--ot-text-sm); font-weight: 600; color: var(--ot-text-2); }
.otdy-search input, .otdy-pick select, .otdy-filters input, .otdy-filters select { min-height: 44px; padding: 0 10px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: transparent; color: var(--ot-text); font: inherit; font-size: var(--ot-text-md); letter-spacing: 0; text-transform: none; font-weight: 400; }
.otdy-pick label, .otdy-pick select, .otdy-filters label { min-width: 0; }
.otdy-pick select, .otdy-search input { width: 100%; box-sizing: border-box; }
.otdy-found { list-style: none; margin: 6px 0 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
.otdy-found button { width: 100%; min-height: 40px; text-align: left; padding: 0 10px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line); background: var(--ot-surface); color: var(--ot-text); font: inherit; cursor: pointer; }
.otdy-pick { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); align-items: end; }
.otdy-pick label { flex: 1 1 130px; }
.otdy-pick label:last-of-type { flex-basis: 170px; }
@media (min-width: 481px) { .otdy-pick label { flex: none; } }
.otdy-pick select { padding: 0 4px; }
.otdy-pick button, .otdy-check { min-height: 44px; padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line-strong); background: var(--ot-btn); box-shadow: var(--ot-btn-shadow); color: var(--ot-text); font: inherit; font-size: var(--ot-text-sm); font-weight: 650; cursor: pointer; }
.otdy-check { margin-top: var(--ot-space-4); background: var(--ot-accent); border-color: var(--ot-accent-edge); color: var(--ot-accent-ink); }
.otdy-pick button:disabled, .otdy-check:disabled { opacity: .5; cursor: not-allowed; }
.otdy-verdict { margin-top: var(--ot-space-4); padding: var(--ot-space-4) 0 0; border-top: 1px solid var(--ot-line); }
.otdy-headline { margin: 0 0 var(--ot-space-3); font-size: var(--ot-text-xl); line-height: 1.25; font-weight: 650; letter-spacing: -0.01em; }
.otdy-bars { display: flex; flex-direction: column; gap: 6px; margin: 0 0 var(--ot-space-3); max-width: 560px; }
.otdy-barrow { display: grid; grid-template-columns: 64px 1fr 40px; align-items: center; gap: var(--ot-space-3); font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.otdy-barrow b { text-align: right; color: var(--ot-text); font-variant-numeric: tabular-nums; }
.otdy-bartrack { height: 8px; border-radius: 2px; background: var(--ot-line); overflow: hidden; }
.otdy-bartrack i { display: block; height: 100%; background: var(--ot-accent-mark); border-radius: 2px; }
.otdy-barrow:nth-child(2) .otdy-bartrack i { background: var(--ot-pos-wr); }
.otdy-filters { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; gap: var(--ot-space-2); margin-bottom: var(--ot-space-3); align-items: end; }
@media (max-width: 520px) { .otdy-filters { grid-template-columns: 1fr 1fr; } .otdy-filters label:first-child { grid-column: 1 / -1; } }
@media (max-width: 360px) { .otdy-filters .ot-chips { grid-column: 1 / -1; } .otdy-filters label { grid-column: 1 / -1; } }
.ots-card table.otdy-picktable { display: table; width: 100%; }
.otdy-list td { padding-top: 0; padding-bottom: 0; height: 60px; vertical-align: middle; }
.ots-card table.otdy-list { display: table; width: 100%; }
.otdy-list .op-cell { min-width: 0; }
.otdy-more { margin-top: var(--ot-space-3); }
.otdy-values { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); }
.otdy-values[hidden] { display: none; }
.otdy-rank { width: 32px; color: var(--ot-muted); font-variant-numeric: tabular-nums; }
.otdy-curve { position: relative; width: 100%; touch-action: pan-y; }
.otdy-curve svg { display: block; max-width: 100%; }
.otdy-tick { fill: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otdy-area { fill: var(--ot-accent-mark); opacity: .1; }
.otdy-line { fill: none; stroke: var(--ot-accent-mark); stroke-width: 2; stroke-linejoin: round; }
.otdy-cross { stroke: var(--ot-muted); stroke-dasharray: 3 3; }
.otdy-dot { fill: var(--ot-accent-mark); stroke: var(--ot-bg); stroke-width: 2; }
.otdy-tip { position: absolute; top: 6px; z-index: 2; pointer-events: none; display: flex; flex-direction: column; gap: 2px; min-width: 150px; padding: var(--ot-space-2) var(--ot-space-3); border-radius: var(--ot-radius-sm); background: var(--ot-raised); border: 1px solid var(--ot-line-strong); box-shadow: 0 6px 20px rgba(0,0,0,.45); font-size: var(--ot-text-xs); color: var(--ot-text-2); }
.otdy-tip strong { color: var(--ot-text); font-size: var(--ot-text-sm); }
.otdy-tip b { color: var(--ot-accent-text); font-variant-numeric: tabular-nums; }
.otdy-valcell { white-space: nowrap; text-align: right; width: 96px; }
.otdy-valcell strong { display: block; font-size: var(--ot-text-lg); font-variant-numeric: tabular-nums; }
.otdy-bar { display: inline-block; width: 80px; height: 4px; border-radius: 2px; background: var(--ot-line); overflow: hidden; }
.otdy-bar i { display: block; height: 100%; background: var(--ot-accent-mark); }
@media (forced-colors: active) { .otdy-bar, .otdy-bartrack { border: 1px solid CanvasText; } .otdy-bartrack .otdy-bar i, .otdy-bar i, .otdy-barrow .otdy-bartrack i { forced-color-adjust: none; background: CanvasText; } .ots-frame .otdy-tick { fill: CanvasText; } }
.otdy-short { display: none; }
.otdy-move { display: inline-block; white-space: nowrap; font-size: var(--ot-text-xs); font-weight: 650; padding: 1px 7px; border-radius: var(--ot-radius-pill); border: 1px solid currentColor; color: var(--ot-text-2); }
.otdy-rank .otdy-move { display: block; width: max-content; margin-top: 2px; padding: 0 5px; }
.otdy-rise { color: var(--ot-pos-rb); background: var(--ot-good-bg); }
.otdy-fall { color: var(--ot-bad); background: var(--ot-bad-bg); }
.otdy-movers { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); align-items: start; }
@media (min-width: 900px) { .otdy-movers { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.otdy-moved { list-style: none; margin: 0; padding: 0; }
.otdy-moved li { border-bottom: 1px solid var(--ot-line); padding: var(--ot-space-2) 0; }
.otdy-movedrow { display: grid; grid-template-columns: minmax(0, 1fr) auto auto auto; align-items: center; gap: var(--ot-space-2); }
.otdy-movedrow .op-cell { min-width: 0; }
.otdy-movedrow strong { min-width: 3ch; text-align: right; font-variant-numeric: tabular-nums; }
.otdy-open { min-height: 44px; min-width: 44px; }
.otdy-movedrow .otdy-move { justify-self: start; }
/* Four views don't fit one row of a phone: two by two. */
@media (max-width: 520px) { .ots-frame .ot-seg { display: grid; grid-template-columns: 1fr 1fr; width: 100%; box-sizing: border-box; } }
/* On a phone the list says "↑ 4" beside the place, so the names keep their room. */
@media (max-width: 520px) { .otdy-rank .otdy-word { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; } }
.otdy-spark { display: block; width: 100%; max-width: 320px; height: 48px; }
/* A phone: the value and the move stack between the name and the button, so a row stays two lines. */
@media (max-width: 420px) { .otdy-movedrow { grid-template-columns: minmax(0, 1fr) auto auto; row-gap: 2px; } .otdy-movedrow .op-cell { grid-area: 1 / 1 / span 2; } .otdy-movedrow strong { grid-area: 1 / 2; align-self: end; } .otdy-movedrow .otdy-move { grid-area: 2 / 2; justify-self: end; align-self: start; } .otdy-open { grid-area: 1 / 3 / span 2; } }
/* The narrowest phones, or larger text (a media query can't see that): the name gets a line of its own. */
li:has(> .otdy-movedrow) { container-type: inline-size; }
@container (max-width: 17.5em) { .otdy-movedrow { display: flex; flex-wrap: wrap; } .otdy-movedrow .op-cell { flex: 1 0 100%; } .otdy-movedrow .otdy-move { margin-right: auto; } }
/* Wide enough for a long bar: it fills the row from beside the name to the number. */
@media (min-width: 700px) {
  .otdy-valcell { width: 55%; }
  .otdy-list .otdy-worth { display: flex; align-items: center; gap: var(--ot-space-4); }
  .otdy-worth .otdy-bar { flex: 1 1 auto; height: 6px; } .otdy-worth strong { order: 1; min-width: 3ch; }
}
@media (max-width: 520px) {
  .otdy-list .op-cell, .otdy-list .op-name { white-space: normal; overflow-wrap: anywhere; }
  .otdy-valcell { width: 72px; }
  .otdy-bar { width: 56px; }
  .otdy-long { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  .otdy-short { display: inline; }
  .ots-card table th, .ots-card table td { padding-left: 6px; padding-right: 6px; }
}
${PLAYER_PIC_CSS}.otdy-mine { display: inline-block; white-space: nowrap; margin-left: var(--ot-space-2); font-size: var(--ot-text-xs); font-weight: 700; color: var(--ot-text-2); text-transform: uppercase; }
.otdy-back { justify-self: center; text-align: center; }
`;
