/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in built.json. */
import { BUILT_CSS } from "../built.styles";

export const css = BUILT_CSS;
export const load = () => import("../Built").then((code) => code.builtTab);
