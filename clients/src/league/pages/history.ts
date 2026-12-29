/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in history.json. */
import { HISTORY_CSS } from "../history.styles";

export const css = HISTORY_CSS;
export const load = () => import("../LeagueHistory").then((code) => code.historyTab);
