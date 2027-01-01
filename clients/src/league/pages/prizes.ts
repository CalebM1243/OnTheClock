/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in prizes.json. */
import { PRIZES_CSS } from "../prizes.styles";

export const css = PRIZES_CSS;
export const load = () => import("../Prizes").then((code) => code.prizesTab);
