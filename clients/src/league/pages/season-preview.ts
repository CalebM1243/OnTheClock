/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in season-preview.json. */
import { SEASON_PREVIEW_CSS } from "../season-preview.styles";

export const css = SEASON_PREVIEW_CSS;
export const load = () => import("../SeasonPreview").then((code) => code.seasonPreviewTab);
