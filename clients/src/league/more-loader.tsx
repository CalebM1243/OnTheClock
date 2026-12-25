/**
 * Loads the pages under More (more-pages.ts) the first time one is wanted. A script that
 * doesn't arrive has two causes, told apart by asking for this page again: if that works,
 * the app was updated since it was opened and the old script is gone, so the page reloads
 * itself once (the open tab is kept in history); if not, the connection is the trouble.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { Loading } from "./Loading";
import type { MoreId } from "./more-meta";
import type { LeagueTab, TabProps } from "./types";

type Pages = Readonly<Record<MoreId, LeagueTab>>;
type Trouble = "updated" | "offline";

/** Set while a reload made for a missing script has not yet led to a page that loads. */
export const RELOADED_KEY = "ontheclock.league.moreReloaded";

let pages: Pages | null = null;
let loading: Promise<Pages> | null = null;

/** The pages' own styles, in the place main.tsx keeps for them among the page's. */
function addStyles(loaded: Pages): void {
  let style = document.querySelector<HTMLStyleElement>("style[data-more-pages]");
  if (style === null) {
    style = document.createElement("style");
    style.dataset.morePages = "";
    document.head.append(style);
  }
  style.textContent = Object.values(loaded)
    .map((page) => page.css ?? "")
    .join("");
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

export function loadMorePages(): Promise<Pages> {
  loading ??= import("./more-pages").then(
    (module) => {
      pages = module.PAGES;
      addStyles(pages);
      forgetReload();
      return pages;
    },
    (error: unknown) => {
      loading = null;
      throw error;
    },
  );
  return loading;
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

/** One page under More: a loading line until its code is here, then the page itself. */
export function MorePage(props: TabProps & { readonly page: MoreId }): JSX.Element {
  const { page, ...shared } = props;
  const [, setArrived] = useState(false);
  const [trouble, setTrouble] = useState<Trouble | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (pages !== null) {
      setArrived(true); // it came between the first draw and now: draw again
      return undefined;
    }
    let live = true;
    setTrouble(null);
    void loadMorePages().then(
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
  // Called, not mounted: pages that share a component keep its state between them.
  if (pages !== null) return pages[page].panel(shared);
  if (trouble !== null) return <NotLoaded why={trouble} onAgain={() => setAttempt((n) => n + 1)} />;
  return <Loading>Opening this page…</Loading>;
}
