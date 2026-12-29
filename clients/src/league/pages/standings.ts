/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in standings.json. */
import { STANDINGS_CSS } from "../standings.styles";

export const css = STANDINGS_CSS;
export const load = () => import("../StandingsTab").then((code) => code.standingsTab);
