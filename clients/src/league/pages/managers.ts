/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in managers.json. */
import { PROFILES_CSS } from "../profiles.styles";

export const css = PROFILES_CSS;
export const load = () => import("../MovesPanel").then((code) => code.managersTab);
