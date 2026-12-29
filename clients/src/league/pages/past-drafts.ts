/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in past-drafts.json. */
import { PAST_DRAFTS_CSS } from "../past-drafts.styles";

export const css = PAST_DRAFTS_CSS;
export const load = () => import("../PastDraftsPage").then((code) => code.pastDraftsTab);
