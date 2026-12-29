import { RESULT_BOARD_CSS } from "./result-board.styles";

/** Our drafts: the season buttons, the lines above the board, the rounds as a list on a
 * narrow screen, and "you by round". */
export const PAST_DRAFTS_CSS = `${RESULT_BOARD_CSS}
.otpd-rounds { list-style: none; margin: 0; padding: 0; }
.otpd-rounds h3 { margin: var(--ot-space-4) 0 var(--ot-space-2); font-size: var(--ot-text-sm); color: var(--ot-muted); }
.otpd-you { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
.otpd-you th, .otpd-you td { text-align: left; padding: var(--ot-space-2) var(--ot-space-2) var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); }
`;
