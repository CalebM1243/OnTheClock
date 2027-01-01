/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in hurt.json. */
import { HURT_CSS } from "../hurt.styles";

export const css = HURT_CSS;
export const load = () => import("../Hurt").then((code) => code.hurtTab);
