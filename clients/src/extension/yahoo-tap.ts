/**
 * Runs in Yahoo's draft room's own page, before the room's scripts, and listens to the
 * draft room's socket. It only listens: it never opens a socket and never sends on one.
 * Only the frame letters the server reads leave the page (`core/yahoo.ts`); chat,
 * presence and everything the page sends stay in it. Until a recording fills in
 * `YAHOO_ROOM`, no socket is the draft's and nothing is heard.
 */
import { forwardable, isDraftSocket } from "../core/yahoo";
import { installSocketTap, type TapWindow } from "./socket-tap";

export const YAHOO_TAP_LINES = "ontheclock-yahoo-lines";
export const YAHOO_TAP_BACKLOG = "ontheclock-yahoo-backlog";
/** A 20-round, 16-team draft, with room. */
export const YAHOO_MAX_BUFFERED = 20_000;

export function installYahooTap(win: TapWindow): boolean {
  return installSocketTap(win, {
    flag: "__ontheclockYahooTap",
    linesKind: YAHOO_TAP_LINES,
    backlogKind: YAHOO_TAP_BACKLOG,
    maxBuffered: YAHOO_MAX_BUFFERED,
    isSocket: (url, base) => isDraftSocket(url, base),
    forwardable,
  });
}
