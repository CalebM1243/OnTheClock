/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in awards.json. */
import { AWARDS_CSS } from "../awards.styles";

export const css = AWARDS_CSS;
export const load = () => import("../Awards").then((code) => code.awardsTab);
