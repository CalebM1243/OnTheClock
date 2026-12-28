/** The rankings page's styles, over the stats page's frame and cards. */
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";

export const RANKINGS_CSS = `
#app { height: auto; display: block; }
.otrk-pickers { display: flex; flex-direction: column; gap: var(--ot-space-2); margin-bottom: var(--ot-space-3); }
.otrk-pickers [aria-label="Position"] { display: grid; grid-template-columns: repeat(auto-fit, minmax(max(44px, 2.6em), 1fr)); gap: var(--ot-space-1); }
.otrk-pickers [aria-label="Position"] button { padding-inline: 0; min-width: 44px; }
.otrk-list { list-style: none; margin: 0; padding: 0; }
.otrk-row { position: relative; display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); min-height: 56px; padding: var(--ot-space-1) 0; border-bottom: 1px solid var(--ot-line); }
.otrk-row[data-gap="true"] { border-bottom: 3px solid var(--ot-field); }
.otrk-row[data-state="over"] { color: var(--ot-muted); }
.otrk-rank { flex: none; min-width: 2.2em; text-align: right; color: var(--ot-muted); font-variant-numeric: tabular-nums; }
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
  .otrk-pickers [aria-label="Position"] { max-width: 560px; }
  .otrk-words { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--ot-space-4); align-content: center; }
  .otrk-words > * { grid-column: 1; }
  .otrk-words > .otrk-game { grid-column: 2; grid-row: 1 / span 2; align-self: center; }
}
.otrk > .ot-btn { margin-top: var(--ot-space-3); }
${PLAYER_PIC_CSS}
`;
