/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in rivalries.json. */
import { RIVALRIES_CSS } from "../rivalries.styles";

export const css = RIVALRIES_CSS;
export const load = () => import("../RivalriesTab").then((code) => code.rivalriesTab);
