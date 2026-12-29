/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in who.json. */
import { WHO_CSS } from "../who.styles";

export const css = WHO_CSS;
export const load = () => import("../WhosLeft").then((code) => code.whosLeftTab);
