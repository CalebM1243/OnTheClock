/**
 * Runs in the ESPN draft room's own page, before any of ESPN's scripts, and listens
 * to the draft room's socket. It only listens: it never sends on that socket and
 * never opens one (ESPN allows one connection per team, and a second one has thrown
 * a person out of their own draft). The wrapper is shared with Yahoo's
 * (`socket-tap.ts`); what is ESPN's own is which socket and which lines.
 */
import { forwardable, isDraftSocket } from "../core/espn";
import { installSocketTap, type TapWindow } from "./socket-tap";

export const TAP_LINES = "ontheclock-espn-lines";
export const TAP_BACKLOG = "ontheclock-espn-backlog";
/** About 2,000 picks' worth of chatter: a 20-round, 16-team draft, with room. */
export const MAX_BUFFERED = 20_000;

export function installTap(win: TapWindow): boolean {
  return installSocketTap(win, {
    flag: "__ontheclockTap",
    linesKind: TAP_LINES,
    backlogKind: TAP_BACKLOG,
    maxBuffered: MAX_BUFFERED,
    isSocket: isDraftSocket,
    forwardable,
  });
}
