/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in compare.json. */
import { TWO_TEAMS_CSS } from "../two-teams.styles";

export const css = TWO_TEAMS_CSS;
export const load = () => import("../TwoTeams").then((code) => code.compareTab);
