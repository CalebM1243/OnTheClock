/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in draft.json. */
import { DRAFT_CSS } from "../draft-styles";

export const css = DRAFT_CSS;
export const load = () => import("../draft-tab").then((code) => code.draftTab);
