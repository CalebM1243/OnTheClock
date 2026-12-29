/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in rosters.json. */
import { ALL_ROSTERS_CSS } from "../all-rosters.styles";

export const css = ALL_ROSTERS_CSS;
export const load = () => import("../AllRosters").then((code) => code.rostersTab);
