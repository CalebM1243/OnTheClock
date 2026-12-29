/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in claims.json. */
import { CLAIMS_CSS } from "../claims.styles";

export const css = CLAIMS_CSS;
export const load = () => import("../ClaimsNight").then((code) => code.claimsTab);
