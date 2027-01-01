/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in recap.json. */
import { RECAP_CSS } from "../recap.styles";

export const css = RECAP_CSS;
export const load = () => import("../MovesPanel").then((code) => code.recapTab);
