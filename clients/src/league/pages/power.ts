/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in power.json. */
import { POWER_CSS } from "../power.styles";

export const css = POWER_CSS;
export const load = () => import("../PowerRankings").then((code) => code.powerTab);
