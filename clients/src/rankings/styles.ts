/** The rankings page's styles, over the stats page's frame and cards. */
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";

export const RANKINGS_CSS = `
#app { height: auto; display: block; }
/* The weeks and the scoring share a line on a phone; on a laptop all three do. */
.otrk-pickers { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); margin-bottom: var(--ot-space-3); }
.ots-frame .otrk-pickers select { flex: 1 1 calc(104 * var(--ot-u)); width: auto; min-width: 0; font-weight: 600; }
.otrk-pickers [aria-label="Position"] { flex: 1 0 100%; display: grid; grid-template-columns: repeat(auto-fit, minmax(max(44px, 2.6em), 1fr)); gap: var(--ot-space-2); }
.otrk-pickers [aria-label="Position"] button { padding-inline: 0; min-width: 44px; }
.otrk-show { margin-bottom: var(--ot-space-3); }
.otrk-among { margin: 0 0 var(--ot-space-2); color: var(--ot-text-2); }
.otrk-list { list-style: none; margin: 0; padding: 0; }
.otrk-row { position: relative; display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); min-height: 56px; margin-inline: calc(-1 * var(--ot-space-4)); padding: var(--ot-space-1) var(--ot-space-4); border-bottom: 1px solid var(--ot-line); background: linear-gradient(90deg, color-mix(in srgb, color-mix(in srgb, var(--team) 30%, var(--ot-surface)) var(--ot-team-wash), var(--ot-surface)), var(--ot-surface) 62%); }
/* The first row's color starts at the card's own edge. */
.otrk > .otrk-list:first-child { margin-top: calc(-1 * var(--ot-space-4)); }
.otrk > .otrk-list:first-child > :first-child { border-radius: var(--ot-radius-lg) var(--ot-radius-lg) 0 0; }
.otrk-row[data-gap="true"] { border-bottom: 3px solid var(--ot-field); }
.otrk-row[data-state="over"] { color: var(--ot-muted); }
.otrk-rank { flex: none; min-width: 1.6em; text-align: center; color: var(--ot-muted); font-variant-numeric: tabular-nums; }
.otrk-words { display: flex; flex: 1 1 0; flex-direction: column; min-width: min(7em, 100%); }
.otrk-name { font-weight: 650; overflow-wrap: anywhere; }
.otrk-mark { display: inline-block; white-space: nowrap; margin-left: var(--ot-space-2); font-size: var(--ot-text-xs); font-weight: 700; color: var(--ot-text-2); text-transform: uppercase; }
.otrk-game { color: var(--ot-muted); font-size: var(--ot-text-sm); line-height: 1.3; }
.otrk-figs { display: flex; flex: none; margin-left: auto; flex-direction: column; align-items: flex-end; font-variant-numeric: tabular-nums; }
.otrk-points { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.otrk-move { font-size: var(--ot-text-xs); color: var(--ot-muted); }
.otrk-move[data-up="true"] { color: var(--ot-gain); }
/* A laptop has room for whom he plays in a column of its own, beside his name. */
@media (min-width: 900px) {
  .otrk-pickers { column-gap: var(--ot-space-5); }
  .ots-frame .otrk-pickers select { flex: none; min-width: 130px; }
  .otrk-pickers [aria-label="Position"] { flex: 0 1 560px; }
  .otrk:not(.otrk-four) .otrk-words { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--ot-space-4); align-content: center; }
  .otrk:not(.otrk-four) .otrk-words > * { grid-column: 1; }
  .otrk:not(.otrk-four) .otrk-words > .otrk-game { grid-column: 2; grid-row: 1 / span 2; align-self: center; }
}
.otrk-four { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--ot-space-3); align-items: start; }
.otrk-four h2.op-pos { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); }
.otrk-four .otrk-row { gap: var(--ot-space-1); }
.otrk-four .otrk-rank { min-width: 1.4em; }
.otrk-four .op-pic { --d: 28px; }
.otrk-four .otrk-name, .otrk-four .otrk-points { font-size: var(--ot-text-sm); }
.otrk-four .otrk-game { font-size: var(--ot-text-xs); }
.otrk-four .ot-btn { width: 100%; margin-top: var(--ot-space-3); }
.otrk > .ot-btn { margin-top: var(--ot-space-3); }
${PLAYER_PIC_CSS}
`;
