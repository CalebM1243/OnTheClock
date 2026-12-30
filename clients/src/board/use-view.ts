/** The Board's tab, kept in the address: a link or Back lands on the tab it means. */
import { useCallback, useEffect, useState } from "preact/hooks";

export type View = "tiers" | "gaps" | "movers" | "notes" | "plan";

const HASH: Record<View, string> = {
  tiers: "#tiers",
  gaps: "#bargains",
  movers: "#movers",
  notes: "#my-notes",
  plan: "#my-plan",
};

/** The tab an address means; #my-list is that tab too, and anything unknown is Tiers. */
export function viewAt(hash: string): View {
  if (hash === "#my-list") return "notes";
  const found = (Object.keys(HASH) as View[]).find((view) => HASH[view] === hash);
  return found ?? "tiers";
}

export function useView(): [View, (view: View) => void] {
  const [view, setView] = useState(() => viewAt(location.hash));
  useEffect(() => {
    const follow = (): void => setView(viewAt(location.hash));
    addEventListener("popstate", follow);
    addEventListener("hashchange", follow);
    return () => {
      removeEventListener("popstate", follow);
      removeEventListener("hashchange", follow);
    };
  }, []);
  const choose = useCallback((next: View): void => {
    if (viewAt(location.hash) !== next) history.pushState(history.state, "", HASH[next]);
    setView(next);
  }, []);
  return [view, choose];
}
