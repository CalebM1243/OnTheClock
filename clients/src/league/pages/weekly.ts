/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in weekly.json. */
import { WEEK_BY_WEEK_CSS } from "../week-by-week.styles";

export const css = WEEK_BY_WEEK_CSS;
export const load = () => import("../MovesPanel").then((code) => code.weeklyTab);
