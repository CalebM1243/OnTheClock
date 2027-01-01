/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in allowed.json. */
import { ALLOWED_CSS } from "../allowed.styles";

export const css = ALLOWED_CSS;
export const load = () => import("../Allowed").then((code) => code.allowedTab);
