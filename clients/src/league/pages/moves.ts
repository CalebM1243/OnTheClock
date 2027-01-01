/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in moves.json. */
import { TRADES_CSS } from "../trades.styles";

export const css = TRADES_CSS;
export const load = () => import("../MovesPanel").then((code) => code.movesTab);
