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

/** The parts a reload was made for that have not loaded since, by name, with commas between.
 * Each part takes only its own name out: the others load all the time. */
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

const reloadedFor = (): readonly string[] =>
  (sessionStorage.getItem(RELOADED_KEY) ?? "").split(",").filter((name) => name !== "");

function forgetReload(name: string): void {
  try {
    const before = reloadedFor();
    const left = before.filter((other) => other !== name);
    if (left.length === before.length) return;
    if (left.length === 0) sessionStorage.removeItem(RELOADED_KEY);
    else sessionStorage.setItem(RELOADED_KEY, left.join(","));
  } catch {
    // Nothing was kept, so there is nothing to forget.
  }
}

/** True the first time only for each part; false where it can't be remembered, so nothing loops. */
function mayReloadByItself(name: string): boolean {
  try {
    const before = reloadedFor();
    if (before.includes(name)) return false;
    sessionStorage.setItem(RELOADED_KEY, [...before, name].join(","));
    return true;
  } catch {
    return false;
  }
}

async function whyMissing(name: string): Promise<Trouble> {
  try {
    const answer = await fetch(location.pathname, { cache: "no-store" });
    if (!answer.ok) return "offline";
  } catch {
    return "offline";
  }
  if (mayReloadByItself(name)) location.reload();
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
 * the component that shows it, with what to show until it is here. `name`: its own among all
 * parts, for the reload above. `slot`: the `data-later` of
 * the style element its styles go in. */
export function part<T>(
  name: string,
  bring: () => Promise<T>,
  cssOf: (loaded: T) => string,
  waiting: JSX.Element = <Loading>Opening this page…</Loading>,
  slot = "more",
) {
  let here: T | null = null;
  let loading: Promise<T> | null = null;
  const waitingFor = new Set<(loaded: T) => void>();
  const load = (): Promise<T> => {
    loading ??= bring().then(
      (loaded) => {
        here = loaded;
        addStyles(slot, cssOf(loaded));
        forgetReload(name);
        for (const run of waitingFor) run(loaded);
        waitingFor.clear();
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
          const why = await whyMissing(name);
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
  /** Runs `run` once the part is here, whichever ask brings it. The answer calls it off. */
  const whenHere = (run: (loaded: T) => void): (() => void) => {
    if (here !== null) run(here);
    else waitingFor.add(run);
    return () => void waitingFor.delete(run);
  };
  return { load, useIt, whenHere, ifLoaded: (): T | null => here };
}
