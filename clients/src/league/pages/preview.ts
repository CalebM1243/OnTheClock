/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in preview.json. */
import { PREVIEW_CSS } from "../preview.styles";

export const css = PREVIEW_CSS;
export const load = () => import("../Preview").then((code) => code.previewTab);
