/**
 * Loads the pages under More (more-pages.ts), and the page of all leagues, the first time
 * one is wanted. A script that
 * doesn't arrive has two causes, told apart by asking for this page again: if that works,
 * the app was updated since it was opened and the old script is gone, so the page reloads
 * itself once (the open tab is kept in history); if not, the connection is the trouble.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { Loading } from "./Loading";
import type { AllLeaguesProps } from "./AllLeagues";
import type { MoreId } from "./more-meta";
import type { LeagueTab, TabProps } from "./types";

type Pages = Readonly<Record<MoreId, LeagueTab>>;
type Trouble = "updated" | "offline";

/** Set while a reload made for a missing script has not yet led to a page that loads. */
export const RELOADED_KEY = "ontheclock.league.moreReloaded";

/** A script's own styles, in the place main.tsx keeps for them among the page's. */
function addStyles(css: string): void {
  let style = document.querySelector<HTMLStyleElement>("style[data-more-pages]");
  if (style === null) {
    style = document.createElement("style");
    style.dataset.morePages = "";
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

function NotLoaded(props: { readonly why: Trouble; readonly onAgain: () => void }): JSX.Element {
  const updated = props.why === "updated";
  return (
    <div class="ots-status">
      <p class="otd-problem" role="alert">
        {updated
          ? "The app was updated since you opened it. Reload to see this page."
          : "This page didn't load. Check your internet, then try again."}
      </p>
      <button
        type="button"
        class="ot-btn"
        onClick={updated ? () => location.reload() : props.onAgain}
      >
        {updated ? "Reload" : "Try again"}
      </button>
    </div>
  );
}

/** A part of the page in a script of its own: `load` brings it once, and `useIt` gives it to
 * the component that shows it, with what to show until it is here. */
function part<T>(bring: () => Promise<T>, cssOf: (loaded: T) => string) {
  let here: T | null = null;
  let loading: Promise<T> | null = null;
  const load = (): Promise<T> => {
    loading ??= bring().then(
      (loaded) => {
        here = loaded;
        addStyles(cssOf(loaded));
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
  const useIt = (): { readonly here: T } | { readonly here: null; readonly wait: JSX.Element } => {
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
      trouble !== null ? (
        <NotLoaded why={trouble} onAgain={again} />
      ) : (
        <Loading>Opening this page…</Loading>
      );
    return { here: null, wait };
  };
  return { load, useIt, ifLoaded: (): T | null => here };
}

const more = part<Pages>(
  () => import("./more-pages").then((module) => module.PAGES),
  (pages) =>
    Object.values(pages)
      .map((page) => page.css ?? "")
      .join(""),
);
export const loadMorePages = more.load;

/** One page under More: a loading line until its code is here, then the page itself. */
export function MorePage(props: TabProps & { readonly page: MoreId }): JSX.Element {
  const { page, ...shared } = props;
  const it = more.useIt();
  // Called, not mounted: pages that share a component keep its state between them.
  return it.here !== null ? it.here[page].panel(shared) : it.wait;
}

const allLeagues = part(
  () => import("./AllLeagues"),
  (module) => module.ALL_LEAGUES_CSS,
);
export const loadAllLeagues = allLeagues.load;

/** Read everything again. Where the page of all leagues never loaded, nothing is kept. */
export const forgetAllLeagues = (): void => allLeagues.ifLoaded()?.forgetWeeks();

/** The page of all leagues, for someone in two or more. */
export function AllLeaguesPage(props: AllLeaguesProps): JSX.Element {
  const it = allLeagues.useIt();
  return it.here !== null ? <it.here.AllLeagues {...props} /> : it.wait;
}
