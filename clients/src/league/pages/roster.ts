/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in roster.json. */
import { WORTH_CSS } from "../roster.styles";

export const css = WORTH_CSS;
export const load = () => import("../RosterTab").then((code) => code.rosterTab);
