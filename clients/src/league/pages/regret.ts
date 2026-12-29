/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in regret.json. */
import { REGRET_CSS } from "../regret.styles";

export const css = REGRET_CSS;
export const load = () => import("../RegretTab").then((code) => code.regretTab);
