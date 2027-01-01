/**
 * Runs in the ESPN draft room's own page, before any of ESPN's scripts, and listens
 * to the draft room's socket. It only listens: it never sends on that socket and
 * never opens one (ESPN allows one connection per team, and a second one has thrown
 * a person out of their own draft).
 *
 * Why so early, and in the page: ESPN's code keeps a reference to `WebSocket` when it
 * loads and opens every draft socket (reconnects too) through it. Installed first,
 * the reference it keeps is ours, so every socket it opens is heard. A script that
 * arrives later hears nothing.
 *
 * The lines that may leave the page (see `forwardable`) are kept in a short buffer and
 * posted to the extension's content script, which starts later and asks for what it
 * missed.
 */
import { forwardable, isDraftSocket } from "../core/espn";

export const TAP_LINES = "ontheclock-espn-lines";
export const TAP_BACKLOG = "ontheclock-espn-backlog";
/** `open: true` when a draft socket opens, `false` when the last open one has closed. */
export const TAP_SOCKET = "ontheclock-espn-socket";
/** About 2,000 picks' worth of chatter: a 20-round, 16-team draft, with room. */
export const MAX_BUFFERED = 20_000;

interface TapWindow {
  WebSocket: typeof WebSocket;
  location: { href: string; origin: string };
  postMessage(message: unknown, origin: string): void;
  addEventListener(type: "message", listener: (event: MessageEvent) => void): void;
  __ontheclockTap?: boolean;
}

export function installTap(win: TapWindow): boolean {
  if (win.__ontheclockTap === true) return false;
  win.__ontheclockTap = true;
  const buffer: string[] = [];

  const forward = (data: unknown): void => {
    const lines = forwardable(data);
    if (lines.length === 0) return;
    for (const line of lines) buffer.push(line);
    if (buffer.length > MAX_BUFFERED) buffer.splice(0, buffer.length - MAX_BUFFERED);
    win.postMessage({ kind: TAP_LINES, lines }, win.location.origin);
  };

  const open = new Set<WebSocket>();
  /** A draft socket closed (or failed) and none is open. */
  let lost = false;
  const socketIs = (up: boolean): void => {
    lost = !up;
    win.postMessage({ kind: TAP_SOCKET, open: up }, win.location.origin);
  };
  const watch = (socket: WebSocket): void => {
    socket.addEventListener("message", (event: MessageEvent) => forward(event.data));
    socket.addEventListener("open", () => {
      open.add(socket);
      socketIs(true);
    });
    socket.addEventListener("close", () => {
      open.delete(socket);
      if (open.size === 0) socketIs(false);
    });
  };

  const Original = win.WebSocket;
  if (typeof Original === "function") {
    // A Proxy, not a subclass: `instanceof WebSocket`, the constants and the
    // prototype all stay exactly as ESPN expects.
    win.WebSocket = new Proxy(Original, {
      construct(target, args: unknown[], newTarget) {
        const socket = Reflect.construct(target, args, newTarget) as WebSocket;
        try {
          if (isDraftSocket(args[0], win.location.href)) watch(socket);
        } catch {
          // Never let our listener break ESPN's socket.
        }
        return socket;
      },
    });
  }

  win.addEventListener("message", (event: MessageEvent) => {
    const data: unknown = event.data;
    if (event.source !== (win as unknown) || typeof data !== "object" || data === null) return;
    if ((data as { kind?: unknown }).kind !== TAP_BACKLOG) return;
    win.postMessage({ kind: TAP_LINES, lines: buffer.slice(), backlog: true }, win.location.origin);
    if (lost) socketIs(false); // it closed before the content script was listening
  });
  return true;
}
