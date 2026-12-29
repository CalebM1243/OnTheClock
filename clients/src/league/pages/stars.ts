/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in stars.json. */
import { ALL_LEAGUE_CSS } from "../all-league.styles";

export const css = ALL_LEAGUE_CSS;
export const load = () => import("../AllLeagueTab").then((code) => code.allLeagueTab);
