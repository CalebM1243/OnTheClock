import { BARS_CSS } from "./bars.styles";
/** The Trades and pickups tab's own styles (after the league page's shared ones). */
export const TRADES_CSS = `${BARS_CSS}
.otl-tiles { list-style: none; margin: 0; padding: 0; display: grid; }
.otl-tiles > li { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 60px; padding: 10px 0; min-width: 0; }
.otl-tiles > li + li { border-top: 1px solid var(--ot-line); }
.otl-tiles > li:first-child { padding-top: 0; }
.otl-tiles .ots-team { margin: 0 2px; }
.otl-tiles > li:last-child { padding-bottom: 0; }
@media (min-width: 700px) {
  .otl-tiles { grid-template-columns: repeat(auto-fill, minmax(max(50% - 24px, min(100%, 230 * var(--ot-u))), 1fr)); column-gap: var(--ot-space-6); }
  .otl-tiles > li:last-child:nth-child(odd) { grid-column: 1 / -1; }
  .otl-tiles > li:nth-child(2) { border-top: 0; padding-top: 0; }
  .otl-tiles > li:nth-last-child(2):nth-child(odd) { padding-bottom: 0; }
}
.otl-tiles > li:only-child { grid-column: 1 / -1; }
.otl-avatars { display: inline-flex; flex: none; }
.otl-avatars .otl-avatar + .otl-avatar { margin-left: -12px; }
.otl-avatar .op-lead { margin-right: 0; }
.otl-avatar { display: inline-flex; align-items: center; justify-content: center; width: 44px; height: 44px; border-radius: 50%; background: var(--ot-surface); flex: none; }
.otl-avatar-text { background: var(--ot-raised); box-shadow: inset 0 0 0 1px var(--ot-line-strong); color: var(--ot-text); font-size: var(--ot-text-sm); font-weight: 700; box-sizing: border-box; }
.otl-trades > .otl-trade { display: block; padding: var(--ot-space-4) 0; }
.otl-trade-head { display: flex; justify-content: space-between; align-items: baseline; gap: var(--ot-space-3); margin-bottom: var(--ot-space-3); }
.otl-trade-head > .otl-team-sub { flex: none; }
.ots-card .otl-trades-note { margin: calc(-1 * var(--ot-space-2)) 0 var(--ot-space-3); }
.otl-trade-title { font-size: var(--ot-text-md); line-height: 1.25; overflow-wrap: anywhere; }
.otl-sides { display: grid; grid-template-columns: 1fr 1fr; }
.otl-side { min-width: 0; padding-right: var(--ot-space-3); }
.otl-side + .otl-side { padding: 0 0 0 var(--ot-space-3); border-left: 1px solid var(--ot-line); }
.otl-side { display: flex; flex-direction: column; justify-content: space-between; gap: var(--ot-space-2); }
.ots-card .otl-side-foot { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; margin: 0; }
.otl-graph { margin-top: var(--ot-space-4); }
.otl-players { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.otl-players li { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; font-weight: 600; line-height: 1.25; overflow-wrap: anywhere; }
.ots-card .otl-gave { margin: 0; color: var(--ot-text-2); font-size: var(--ot-text-base); overflow-wrap: anywhere; }
/* The narrowest phones: one side under the other, and names without their discs in the table. */
@media (max-width: 360px) {
  .otl-sides { grid-template-columns: minmax(0, 1fr); }
  .otl-side { padding-right: 0; }
  .otl-side + .otl-side { margin-top: var(--ot-space-4); padding: var(--ot-space-4) 0 0; border-left: 0; border-top: 1px solid var(--ot-line); }
  .otl-table .otl-cell-team .ots-team { display: none; }
}
.otl-lately-tabs { display: flex; flex-wrap: wrap; gap: 2px; padding: 3px; margin-bottom: var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); }
.otl-lately-tabs button { flex: 0 0 auto; min-width: 40px; min-height: 44px; padding: 0 var(--ot-space-1); border: 0; border-radius: var(--ot-radius-sm); background: transparent; color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otl-lately-tabs button:hover:not([aria-pressed="true"]) { color: var(--ot-text); background: var(--ot-raised); }
.otl-lately-tabs button[aria-pressed="true"] { background: var(--ot-text); color: var(--ot-bg); }
@media (min-width: 900px) { .otl-lately-tabs { align-self: flex-start; width: fit-content; max-width: 100%; } }
@media (forced-colors: active) { .otl-lately-tabs button[aria-pressed="true"] { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
.otl-lately-count { margin-left: 2px; font-variant-numeric: tabular-nums; font-weight: 400; }
.otl-lately-day { margin: var(--ot-space-4) 0 var(--ot-space-2); font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.otl-lately-days > section:first-child > .otl-lately-day { margin-top: 0; }
.otl-lately-list { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); }
@media (min-width: 900px) { .otl-lately-list { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.otl-move { min-width: 0; padding: var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); }
.otl-move[data-kind="trade"] { background: var(--ot-raised); box-shadow: var(--ot-card-shadow); }
.otl-move[data-mine] { border-color: var(--ot-accent-mark); box-shadow: 0 0 0 1px var(--ot-accent-mark); }
.otl-mv-pickup { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otl-lately-team { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; }
.otl-lately-team .otl-team-name { min-width: 0; overflow-wrap: anywhere; }
.otl-mv-players { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otl-mv-player { display: flex; align-items: center; gap: var(--ot-space-2); min-height: 44px; margin-top: var(--ot-space-1); min-width: 0; }
.otl-mv-words { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otl-mv-words small { color: var(--ot-muted); }
.otl-mv-mark { margin-left: auto; flex: none; font-size: var(--ot-text-lg); font-weight: 700; }
.otl-mv-player[data-way="added"] .otl-mv-mark { color: var(--ot-good); }
.otl-mv-player[data-way="dropped"] { font-size: var(--ot-text-sm); }
.otl-mv-player[data-way="dropped"] .op-pic { opacity: .5; filter: grayscale(1); }
.otl-mv-player[data-way="dropped"] strong { color: var(--ot-muted); font-weight: 600; }
.otl-mv-player[data-way="dropped"] .otl-mv-mark { color: var(--ot-muted); }
.otl-extras { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: var(--ot-space-1); }
.otl-extras li { padding: 2px var(--ot-space-2); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-sm); font-size: var(--ot-text-xs); }
.otl-mv-title { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-xs); font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--ot-text-2); }
.otl-mv-sides { position: relative; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-5); }
.otl-mv-side { display: flex; flex-direction: column; min-width: 0; }
.otl-mv-got { margin: var(--ot-space-1) 0 0; font-size: var(--ot-text-xs); color: var(--ot-muted); }
.otl-mv-arrow { position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%); color: var(--ot-text-2); }
/* With larger text two sides squeeze each name into a column of letters: one under the other. */
.otl-mv-trade { container-type: inline-size; }
@container (max-width: 15rem) { .otl-mv-sides { grid-template-columns: minmax(0, 1fr); } .otl-mv-arrow { display: none; } }
@media (forced-colors: active) { .otl-move[data-mine] { border: 2px solid Highlight; } }
.otl-new { display: inline-block; width: 8px; height: 8px; margin-left: 6px; border-radius: 50%; background: var(--ot-accent-mark); vertical-align: middle; }
@media (forced-colors: active) { .otl-new { background: CanvasText; } }
`;
