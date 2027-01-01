/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in players.json. */
import { PLAYERS_CSS } from "../players.styles";

export const css = PLAYERS_CSS;
export const load = () => import("../AllPlayers").then((code) => code.playersTab);
