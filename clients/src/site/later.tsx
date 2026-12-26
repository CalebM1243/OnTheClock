/**
 * A part of a page in a script of its own, loaded the first time it is wanted. A script that
 * doesn't arrive has two causes, told apart by asking for this page again: if that works,
 * the app was updated since it was opened and the old script is gone, so the page reloads
 * itself once (the open tab is kept in history); if not, the connection is the trouble.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { Loading } from "../league/Loading";
import { CHECK_INTERNET } from "./ask-again";
import { Problem } from "./Problem";

type Trouble = "updated" | "offline";

/** Set while a reload made for a missing script has not yet led to a page that loads. */
export const RELOADED_KEY = "ontheclock.league.moreReloaded";

/** A script's own styles, in the place the page keeps for them among its own. */
function addStyles(slot: string, css: string): void {
  if (css === "") return;
  let style = document.querySelector<HTMLStyleElement>(`style[data-later="${slot}"]`);
  if (style === null) {
    style = document.createElement("style");
    style.dataset.later = slot;
    document.head.append(style);
  }
  style.append(css);
}

function forgetReload(): void {
  try {
    sessionStorage.removeItem(RELOADED_KEY);
  } catch {
    // Nothing was kept, so there is nothing to forget.
  }
}

/** True the first time only; false where it can't be remembered, so nothing loops. */
function mayReloadByItself(): boolean {
  try {
    if (sessionStorage.getItem(RELOADED_KEY) !== null) return false;
    sessionStorage.setItem(RELOADED_KEY, "1");
    return true;
  } catch {
    return false;
  }
}

async function whyMissing(): Promise<Trouble> {
  try {
    const answer = await fetch(location.pathname, { cache: "no-store" });
    if (!answer.ok) return "offline";
  } catch {
    return "offline";
  }
  if (mayReloadByItself()) location.reload();
  return "updated";
}

function NotLoaded(props: {
  readonly what: string;
  readonly why: Trouble;
  readonly onAgain: () => void;
}): JSX.Element {
  const updated = props.why === "updated";
  return (
    <Problem
      what={props.what}
      message={
        updated ? "The app was updated since you opened it. Reload to see it." : CHECK_INTERNET
      }
      onRetry={updated ? () => location.reload() : props.onAgain}
      button={updated ? "Reload" : undefined}
    />
  );
}

/** A part of the page in a script of its own: `load` brings it once, and `useIt` gives it to
 * the component that shows it, with what to show until it is here. `slot`: the `data-later` of
 * the style element its styles go in. */
export function part<T>(
  bring: () => Promise<T>,
  cssOf: (loaded: T) => string,
  waiting: JSX.Element = <Loading>Opening this page…</Loading>,
  slot = "more",
) {
  let here: T | null = null;
  let loading: Promise<T> | null = null;
  const load = (): Promise<T> => {
    loading ??= bring().then(
      (loaded) => {
        here = loaded;
        addStyles(slot, cssOf(loaded));
        forgetReload();
        return loaded;
      },
      (error: unknown) => {
        loading = null;
        throw error;
      },
    );
    return loading;
  };
  const useIt = (
    what: string,
  ): { readonly here: T } | { readonly here: null; readonly wait: JSX.Element } => {
    const [, setArrived] = useState(false);
    const [trouble, setTrouble] = useState<Trouble | null>(null);
    const [attempt, setAttempt] = useState(0);
    useEffect(() => {
      if (here !== null) {
        setArrived(true); // it came between the first draw and now: draw again
        return undefined;
      }
      let live = true;
      setTrouble(null);
      void load().then(
        () => {
          if (live) setArrived(true);
        },
        async () => {
          const why = await whyMissing();
          if (live) setTrouble(why);
        },
      );
      return () => {
        live = false;
      };
    }, [attempt]);
    if (here !== null) return { here };
    const again = (): void => setAttempt((n) => n + 1);
    const wait =
      trouble !== null ? <NotLoaded what={what} why={trouble} onAgain={again} /> : waiting;
    return { here: null, wait };
  };
  return { load, useIt, ifLoaded: (): T | null => here };
}
