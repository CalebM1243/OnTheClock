/** The big screen's place on the live draft page: its code (BigScreen.tsx) is fetched when
 * "Big screen" is first pressed. */
import type { JSX } from "preact";
import { useCallback, useEffect, useState } from "preact/hooks";

import type { BigScreenProps } from "./BigScreen";

type Screen = typeof import("./BigScreen").BigScreen;

export function useBigScreen(): {
  readonly isOpen: boolean;
  readonly open: () => void;
  readonly close: () => void;
} {
  const [isOpen, setOpen] = useState(false);
  const open = useCallback(() => setOpen(true), []);
  const close = useCallback(() => setOpen(false), []);
  return { isOpen, open, close };
}

export function BigScreenLater(props: BigScreenProps): JSX.Element | null {
  const [loaded, setLoaded] = useState<{ readonly Screen: Screen } | "failed" | null>(null);
  useEffect(() => {
    let live = true;
    import("./BigScreen").then(
      (code) => {
        if (live) setLoaded({ Screen: code.BigScreen });
      },
      () => {
        if (live) setLoaded("failed");
      },
    );
    return () => {
      live = false;
    };
  }, []);
  if (loaded === null) return null;
  if (loaded === "failed") {
    return (
      <p class="ots-status" role="alert">
        The big screen didn't load. Reload the page to try again.
      </p>
    );
  }
  return <loaded.Screen {...props} />;
}
