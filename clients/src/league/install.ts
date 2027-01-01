/**
 * Keeping the site on a phone as an app (issue #1192): what this browser can do about it.
 * Made once, as the page loads, so the browser's install event (which can come before the
 * card) is kept. No card logic here (KeepOnPhone.tsx).
 */

/** Chrome's `beforeinstallprompt` event. */
export interface InstallEvent {
  preventDefault(): void;
  prompt(): Promise<unknown>;
  readonly userChoice: Promise<{ readonly outcome: "accepted" | "dismissed" }>;
}

export interface InstallWindow {
  readonly navigator: {
    readonly userAgent: string;
    readonly maxTouchPoints?: number;
    readonly standalone?: boolean;
  };
  matchMedia(query: string): { readonly matches: boolean };
  addEventListener(type: string, listener: (event: Event) => void): void;
}

export interface InstallOffer {
  /** A phone or tablet: something held and touched. */
  readonly phone: boolean;
  /** An iPhone or iPad, where the person does it from Safari's share menu. */
  readonly ios: boolean;
  /** Already opened from the home screen. */
  readonly standalone: boolean;
  /** The browser can ask by itself, once. */
  canAsk(): boolean;
  /** The browser says it has been added, in this visit. */
  added(): boolean;
  /** Ask with the kept event: true when the person said yes. Needs a tap. */
  ask(): Promise<boolean>;
  /** Told when `canAsk` or `added` changes; returns how to stop. */
  watch(changed: () => void): () => void;
}

export function installOffer(win: InstallWindow): InstallOffer {
  const { navigator } = win;
  let kept: InstallEvent | null = null;
  let done = false;
  const watchers = new Set<() => void>();
  const tell = (): void => watchers.forEach((changed) => changed());
  win.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault(); // or the browser asks as well
    kept = event as unknown as InstallEvent;
    tell();
  });
  win.addEventListener("appinstalled", () => {
    done = true;
    tell();
  });
  return {
    phone: win.matchMedia("(hover: none) and (pointer: coarse)").matches,
    ios:
      /iPhone|iPad|iPod/.test(navigator.userAgent) ||
      // An iPad says it is a Mac, but no Mac has a touch screen.
      (navigator.userAgent.includes("Macintosh") && (navigator.maxTouchPoints ?? 0) > 1),
    standalone:
      navigator.standalone === true || win.matchMedia("(display-mode: standalone)").matches,
    canAsk: () => kept !== null,
    added: () => done,
    async ask() {
      const event = kept;
      if (event === null) return false;
      kept = null; // it works once
      try {
        await event.prompt();
        return (await event.userChoice).outcome === "accepted";
      } catch {
        return false;
      }
    },
    watch(changed) {
      watchers.add(changed);
      return () => void watchers.delete(changed);
    },
  };
}
