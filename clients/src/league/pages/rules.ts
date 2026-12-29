/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in rules.json. */
import { LEAGUE_RULES_CSS } from "../rules.styles";

export const css = LEAGUE_RULES_CSS;
export const load = () => import("../LeagueRules").then((code) => code.rulesTab);
