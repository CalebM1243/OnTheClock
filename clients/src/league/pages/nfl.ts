/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in nfl.json. */
import { NFL_GAME_CSS } from "../nfl-game.styles";
import { NFL_CSS } from "../nfl.styles";

export const css = `${NFL_CSS}${NFL_GAME_CSS}`;
export const load = () => import("../NflGames").then((code) => code.nflTab);
