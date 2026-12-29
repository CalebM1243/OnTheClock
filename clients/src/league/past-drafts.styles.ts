import { RESULT_BOARD_CSS } from "./result-board.styles";

/** Our drafts: the season buttons, the lines above the board, the rounds as a list on a
 * narrow screen, and "you by round". */
export const PAST_DRAFTS_CSS = `${RESULT_BOARD_CSS}
.otpd-rounds { list-style: none; margin: 0; padding: 0; }
.otpd-rounds h3 { margin: var(--ot-space-4) 0 var(--ot-space-2); font-size: var(--ot-text-sm); color: var(--ot-muted); }
.otpd-rounds li[data-step] { padding-inline: var(--ot-space-2); border-radius: var(--ot-radius-sm); }
.otpd-rounds li[data-step="0"] { background: color-mix(in srgb, var(--ot-loss) 40%, var(--ot-surface)); }
.otpd-rounds li[data-step="1"] { background: color-mix(in srgb, var(--ot-loss) 22%, var(--ot-surface)); }
.otpd-rounds li[data-step="3"] { background: color-mix(in srgb, var(--ot-gain) 12%, var(--ot-surface)); }
.otpd-rounds li[data-step="4"] { background: color-mix(in srgb, var(--ot-gain) 24%, var(--ot-surface)); }
/* On a colored row the small line takes the text color, to stay readable. */
.otpd-rounds li[data-step] .otl-team-sub { color: var(--ot-text); }
@media (min-width: 700px) { .otpd-first { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 18rem), 1fr)); column-gap: var(--ot-space-5); } }
.otpd-you { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
.otpd-you th, .otpd-you td { text-align: left; padding: var(--ot-space-2) var(--ot-space-2) var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); }
/* Too narrow for four columns (very large text): each band says its three numbers by name. */
.otpd-fit { container-type: inline-size; }
@container (max-width: 14rem) {
  .otpd-you, .otpd-you tbody, .otpd-you tr, .otpd-you tbody th, .otpd-you td { display: block; }
  .otpd-you thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .otpd-you tr { border-bottom: 1px solid var(--ot-line); }
  .otpd-you th, .otpd-you td { border: 0; padding-block: 2px; }
  .otpd-you td::before { content: attr(data-said) ": "; color: var(--ot-muted); }
}
`;
