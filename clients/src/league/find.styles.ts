/** Styles of the Waivers tab's "Look up a player" card (FindPlayer.tsx). The field is at least
 * 16 px so an iPhone doesn't zoom in on it. */
import { LAST_GAMES_CSS } from "../player/last-games.styles";
import { FREE_MEETS_CSS, MEETS_CSS } from "./meets.styles";
export const FIND_CSS = `${LAST_GAMES_CSS}${MEETS_CSS}${FREE_MEETS_CSS}
/* One column: a card with a form otherwise puts its heading beside it on a wide screen, and
 * a column as wide as the field wants to be runs off a narrow one. */
.ots-frame .otl-find { grid-template-columns: minmax(0, 1fr); }
.otl-find-form { display: flex; gap: var(--ot-space-2); }
.otl-find-form input { flex: 1 1 0; min-width: 0; box-sizing: border-box; height: 44px; padding: 0 var(--ot-space-3); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: transparent; color: var(--ot-text); font: inherit; font-size: max(16px, 1em); }
.ots-frame .otl-find-form .ot-btn { flex: none; min-height: 44px; }
.otl-find-said p, .otl-find-wait { margin: var(--ot-space-3) 0 0; }
.otl-find-wait { color: var(--ot-muted); }
.otl-find .otl-rows { margin-top: var(--ot-space-2); }
.otl-find-state { display: block; color: var(--ot-text); font-weight: 600; }
/* The same field inside the free players card. */
.ots-frame .otl-find-in { display: block; margin-bottom: var(--ot-space-1); }
/* "Best free players" (FreePlayers.tsx). The positions scroll sideways where they don't fit. */
.ots-frame .otl-free { grid-template-columns: minmax(0, 1fr); }
/* The title, with the way to every player at its end. */
.otl-free-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-4) var(--ot-space-2); margin: calc(-1 * var(--ot-space-1)) 0 var(--ot-space-4); }
/* A way to another page, so it reads as a link with its arrow. Its tap area is taller than the
   title's line and hangs out of it evenly, and the title sits a little into the card's top
   padding: the two stay level and the first free player stays on the first screen. */
.otl-free-acts { display: flex; align-items: center; gap: var(--ot-space-3); margin-left: auto; }
.otl-free-head button:not(.otl-free-look) { min-height: 40px; margin-block: -8px; padding: 0 0 0 var(--ot-space-2); border-color: transparent; background: none; box-shadow: none; color: var(--ot-link); }
.otl-free-head button:not(.otl-free-look)::after { content: ""; box-sizing: border-box; width: 7px; height: 7px; margin: 0 3px 0 6px; border-right: 2px solid currentColor; border-bottom: 2px solid currentColor; transform: rotate(-45deg); }
.otl-free-head h2 { margin: 0; }
/* One row where it fits: the positions and "Still to play". */
.otl-free-tools { display: flex; flex-wrap: wrap; align-items: stretch; justify-content: flex-end; gap: var(--ot-space-2); }
.otl-free-tabs { flex: 1 1 280px; display: flex; flex-wrap: wrap; gap: 2px; padding: 3px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); }
.otl-free-tabs button { flex: 1 0 auto; min-width: 40px; min-height: 44px; padding: 0 var(--ot-space-2); border: 0; border-radius: var(--ot-radius-sm); background: transparent; color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otl-free-tabs button:hover:not([aria-pressed="true"]) { color: var(--ot-text); background: var(--ot-raised); }
.otl-free-tabs button[aria-pressed="true"] { background: var(--ot-text); color: var(--ot-bg); }
@media (forced-colors: active) { .otl-free-tabs button[aria-pressed="true"] { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
/* Whose points: two buttons, as wide as their words. */
.otl-free-tabs.otl-free-order { flex: 0 1 auto; }
/* On a phone they take a line of their own: a thin one, so the first player stays in sight. */
@media (max-width: 599px) { .otl-free-tabs.otl-free-order { margin-top: calc(-1 * var(--ot-space-1)); padding: 0; border: 0; box-shadow: inset 0 0 0 1px var(--ot-line); } }
.otl-free-rest { min-height: 44px; margin-block: -12px; padding: 0; border: 0; background: none; color: var(--ot-link); font: inherit; font-weight: 600; cursor: pointer; }
/* Room for the first rows, so the cards under them are not pushed away as they arrive. */
.otl-free-wait { min-height: 60vh; }
.otl-free-lead, .otl-free-wait { margin: var(--ot-space-2) 0 var(--ot-space-1); color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-free-lead { margin-block: var(--ot-space-1); }
@media (max-width: 599px) { .otl-free-lead { margin-top: 0; } }
/* A chip that stays pressed in. The box itself is drawn over it, unseen, so a tap and the
   keyboard are its own. */
.otl-free-still { position: relative; display: flex; align-items: center; margin-right: auto; min-height: 44px; padding: 0 var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); color: var(--ot-text-2); font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otl-free-still input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
.otl-free-still:has(input:checked) { border-color: var(--ot-text); background: var(--ot-text); color: var(--ot-bg); }
.otl-free-still:has(input:focus-visible) { outline: 2px solid var(--ot-link); outline-offset: 2px; }
/* Beside "All players" on the title's line, and hanging out of it as that does. */
.otl-free-look { display: flex; flex: none; align-items: center; justify-content: center; width: 44px; min-height: 44px; margin-block: -10px; padding: 0; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: transparent; color: var(--ot-text-2); cursor: pointer; }
.otl-free-look[aria-expanded="true"] { border-color: var(--ot-text); background: var(--ot-text); color: var(--ot-bg); }
.otl-free-look svg { fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; }
@media (forced-colors: active) { .otl-free-still:has(input:checked), .otl-free-look[aria-expanded="true"] { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
.otl-free-field { margin-top: var(--ot-space-3); }
/* "All": each position under its heading, two beside each other where the card has room.
   Those who would help take its whole width, so an opened row's drops have it. */
.otl-free-groups { container-type: inline-size; }
.otl-free-grid { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-4) var(--ot-space-5); align-items: start; }
@container (min-width: 560px) {
  .otl-free-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .otl-free-group[data-help] { grid-column: 1 / -1; }
}
.otl-free-group-head { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-2); border-bottom: 1px solid var(--ot-line); }
.otl-free-group-head h3 { margin: 0; padding: var(--ot-space-1) 0; font-family: var(--ot-font-head); font-size: var(--ot-text-base); }
.otl-free-group-head button { min-width: 44px; min-height: 40px; padding: 0 0 0 var(--ot-space-3); border: 0; background: transparent; color: var(--ot-link); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; text-align: right; cursor: pointer; }
.otl-free-group-head button::after { content: ""; display: inline-block; width: 6px; height: 6px; margin: 0 2px 1px 6px; border-right: 2px solid currentColor; border-bottom: 2px solid currentColor; transform: rotate(-45deg); }
/* A free player: one slim row, his name on the left and his figures on the right. */
.otl-advice.otl-slim { padding: var(--ot-space-2) 0; }
/* The first one too: his name stands clear of the line under its head. */
.otl-free .otl-jobs > .otl-slim:first-child { padding-top: var(--ot-space-2); }
.otl-slim-row { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 44px; }
.otl-slim-row > .otl-half { flex: 1 1 0; }
.otl-slim .op-pic { --d: 40px; }
.otl-slim-open, .otl-slim-plain { display: flex; flex: none; align-items: center; justify-content: flex-end; min-width: 44px; min-height: 44px; }
.otl-slim-open { gap: var(--ot-space-2); padding: 0; border: 0; background: transparent; color: var(--ot-text); font: inherit; cursor: pointer; }
.otl-slim-open::after { content: ""; width: 7px; height: 7px; border: solid var(--ot-muted); border-width: 0 2px 2px 0; transform: translateY(-2px) rotate(45deg); }
.otl-slim-open[aria-expanded="true"]::after { transform: translateY(2px) rotate(225deg); }
/* The same room without the chevron, so the points stand in one column. */
.otl-slim-plain { padding-right: calc(var(--ot-space-2) + 10px); }
.otl-slim-figs { display: flex; flex-direction: column; align-items: flex-end; line-height: 1.2; font-variant-numeric: tabular-nums; }
.otl-slim-pts { font-family: var(--ot-font-head); font-size: var(--ot-text-xl); font-weight: 700; }
/* Done for the week: the word where his points would be, the row quieter. */
.otl-slim[data-gone] .op-pic { opacity: 0.5; }
.otl-slim[data-gone] :is(.otl-job-title, .otl-slim-pts) { color: var(--ot-muted); }
.otl-slim[data-gone] .otl-slim-pts { font-size: var(--ot-text-sm); }
.otl-slim-gain { color: var(--ot-gain); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-slim-figs[data-lead="gain"] .otl-slim-pts { color: var(--ot-gain); }
/* How owned he is takes only the room left on his second line: where it does not fit whole,
   it wraps out of sight. */
.otl-slim .op-meta > .otl-owned { display: flex; flex: 1 1 0; flex-wrap: wrap; min-width: 0; height: 1.3em; overflow: hidden; }
.otl-owned::before { content: ""; height: 1.3em; }
.otl-owned > span { white-space: nowrap; }
.otl-owned-bar { display: inline-block; width: 32px; height: 5px; margin-right: var(--ot-space-1); vertical-align: middle; border-radius: var(--ot-radius-sm); background: var(--ot-line); overflow: hidden; }
.otl-owned-bar > span { display: block; height: 100%; background: var(--ot-muted); }
/* A contrast theme drops the fills: the bar keeps an edge, and its share the text's color. */
@media (forced-colors: active) { .otl-owned-bar { box-sizing: border-box; border: 1px solid CanvasText; } .otl-owned-bar > span { background: CanvasText; forced-color-adjust: none; } }
.otl-lately { min-height: 6.5rem; font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.otl-lately p { margin: var(--ot-space-1) 0; }
.otl-lately .ot-peek-games { margin: 0; }
.otl-lately-again, .otl-lately-full { min-height: 44px; }
.otl-lately-again { padding: 0; border: 0; background: none; color: var(--ot-link); font: inherit; font-weight: 700; cursor: pointer; }
.otl-slim-more { padding-top: var(--ot-space-2); }
.otl-slim-more > p { margin: 0 0 var(--ot-space-1); font-size: var(--ot-text-sm); color: var(--ot-text-2); }
/* A lost read stands as tall as the wait for it did: the page under it doesn't move. */
.otl-free [aria-busy="true"], .otl-free > [aria-live]:has(> .ots-problem-row) { display: flow-root; min-height: 120px; }
.otl-free .otl-drops-box [aria-busy="true"] { min-height: 44px; }
.otl-drops-box { grid-column: 1 / -1; display: flex; flex-direction: column; align-items: stretch; }
.otl-drops-open { align-self: flex-start; min-height: 44px; padding: 0; border: 0; background: transparent; color: var(--ot-link); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otl-drops-open:hover { text-decoration: underline; text-underline-offset: 3px; }
.otl-drops-lead { margin: 0 0 var(--ot-space-1); color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-drops { list-style: none; margin: 0; padding: 0; }
.otl-drop-head { display: flex; align-items: baseline; justify-content: space-between; gap: var(--ot-space-3); margin: 0; padding: var(--ot-space-2) 0 var(--ot-space-1); border-top: 1px solid var(--ot-line); font-weight: 600; }
.otl-drop-group { list-style: none; margin: 0; padding: 0; }
.otl-drop { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 44px; padding: var(--ot-space-1) 0; border-top: 1px solid var(--ot-line); }
.otl-drop-who { flex: 1; display: flex; flex-direction: column; gap: 2px; min-width: 0; line-height: 1.25; }
.otl-drop-who strong { font-weight: 650; overflow-wrap: anywhere; }
.otl-drop[data-cant] strong { color: var(--ot-muted); }
.otl-drop-ours { color: var(--ot-text); font-weight: 600; }
.otl-drop-gain { flex: none; font-weight: 700; font-variant-numeric: tabular-nums; }
.otl-drop-gain[data-tone="up"] { color: var(--ot-gain); }
.otl-drop-gain[data-tone="down"] { color: var(--ot-loss); }
.otl-drop-unit { color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 400; }
.otl-find-sr { position: absolute; width: 1px; height: 1px; margin: -1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
`;
