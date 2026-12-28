/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in odds.json. */
import { BRACKET_CSS } from "../bracket.styles";
import { SCRUB_CSS } from "../chart-scrub.styles";
import { ODDS_CSS } from "../odds.styles";

export const css = `${ODDS_CSS}${SCRUB_CSS}${BRACKET_CSS}`;
export const load = () => import("../Odds").then((code) => code.oddsTab);
