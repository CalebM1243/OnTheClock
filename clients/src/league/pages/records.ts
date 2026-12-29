/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in records.json. */
import { RECORDS_CSS } from "../records.styles";

export const css = RECORDS_CSS;
export const load = () => import("../RecordBook").then((code) => code.recordsTab);
