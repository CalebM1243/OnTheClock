/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in luck.json. */
import { LUCK_CSS } from "../luck.styles";

export const css = LUCK_CSS;
export const load = () => import("../LuckTab").then((code) => code.luckTab);
