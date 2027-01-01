/** What a page that still shows something says of a league that hasn't started: only what
 * is missing (issue #2781). The pages that show nothing keep "This page opens then." */
import { BEFORE_WEEK_ONE, NOT_DRAFTED_TEXT } from "./load";

export const PLAYERS_LATER = "Your players show here once week 1 starts.";
export const SCORES_LATER = "Your league's scores show here once week 1 starts.";

/** Whether the words are the two that say a page is closed. */
export const saysClosed = (message: string): boolean =>
  message === BEFORE_WEEK_ONE || message === NOT_DRAFTED_TEXT;
