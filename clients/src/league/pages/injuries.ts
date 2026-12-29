/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in injuries.json. */
import { INJURY_CSS } from "../injury.styles";

export const css = INJURY_CSS;
export const load = () => import("../InjuryTab").then((code) => code.injuryTab);
