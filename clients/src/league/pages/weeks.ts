/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in weeks.json. */
import { WEEKS_AHEAD_CSS } from "../weeks-ahead.styles";

export const css = WEEKS_AHEAD_CSS;
export const load = () => import("../WeeksAhead").then((code) => code.weeksTab);
