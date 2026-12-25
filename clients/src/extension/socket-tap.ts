/**
 * The listener that an ESPN or Yahoo draft room's page script installs: it wraps the
 * page's `WebSocket` so every socket the room opens through it is heard, and posts the
 * lines that may leave the page (see each platform's `forwardable`) to the content
 * script, which starts later and asks for what it missed.
 *
 * It only listens: it never opens a socket and never sends on one (ESPN allows one
 * connection per team, and a second one has thrown a person out of their own draft).
 * Installed first, the `WebSocket` reference the page's code keeps is ours; a script
 * that arrives later hears nothing.
 */

export interface TapWindow {
  WebSocket: typeof WebSocket;
  location: { href: string; origin: string };
  postMessage(message: unknown, origin: string): void;
  addEventListener(type: "message", listener: (event: MessageEvent) => void): void;
  __ontheclockTap?: boolean;
  __ontheclockYahooTap?: boolean;
}

export interface TapSpec {
  /** The window flag that says the tap is installed (a second install does nothing). */
  readonly flag: "__ontheclockTap" | "__ontheclockYahooTap";
  /** The message kind lines are posted with, and the kind that asks for the backlog. */
  readonly linesKind: string;
  readonly backlogKind: string;
  /** About how many lines are kept for a content script that starts late. */
  readonly maxBuffered: number;
  /** Whether a socket opened to this address is the draft's. */
  readonly isSocket: (url: unknown, base: string) => boolean;
  /** The lines of one socket message that may leave the page. */
  readonly forwardable: (data: unknown) => string[];
}

export function installSocketTap(win: TapWindow, spec: TapSpec): boolean {
  if (win[spec.flag] === true) return false;
  win[spec.flag] = true;
  const buffer: string[] = [];

  const forward = (data: unknown): void => {
    const lines = spec.forwardable(data);
    if (lines.length === 0) return;
    for (const line of lines) buffer.push(line);
    if (buffer.length > spec.maxBuffered) buffer.splice(0, buffer.length - spec.maxBuffered);
    win.postMessage({ kind: spec.linesKind, lines }, win.location.origin);
  };

  const Original = win.WebSocket;
  if (typeof Original === "function") {
    // A Proxy, not a subclass: `instanceof WebSocket`, the constants and the
    // prototype all stay exactly as the room's code expects.
    win.WebSocket = new Proxy(Original, {
      construct(target, args: unknown[], newTarget) {
        const socket = Reflect.construct(target, args, newTarget) as WebSocket;
        try {
          if (spec.isSocket(args[0], win.location.href)) {
            socket.addEventListener("message", (event: MessageEvent) => forward(event.data));
          }
        } catch {
          // Never let our listener break the room's socket.
        }
        return socket;
      },
    });
  }

  win.addEventListener("message", (event: MessageEvent) => {
    const data: unknown = event.data;
    if (event.source !== (win as unknown) || typeof data !== "object" || data === null) return;
    if ((data as { kind?: unknown }).kind !== spec.backlogKind) return;
    win.postMessage(
      { kind: spec.linesKind, lines: buffer.slice(), backlog: true },
      win.location.origin,
    );
  });
  return true;
}
