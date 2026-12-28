/**
 * The question mark that opens a page's short explanation. A page names its help
 * (`useHelp`), and the button stands in the header beside Search, where it takes no height
 * from the page. The sheet (site/PageHelp.tsx) and every page's words are loaded the first
 * time one is opened.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

export const HELP_LABEL = "How to read this page";

/** The help of what is drawn now, the latest last, and who wants to hear of a change. */
const shown: string[] = [];
const watchers = new Set<() => void>();

/** Names this page's help for as long as the caller is drawn. */
export function useHelp(key: string | undefined): void {
  useEffect(() => {
    if (key === undefined) return;
    shown.push(key);
    watchers.forEach((tell) => tell());
    return () => {
      shown.splice(shown.lastIndexOf(key), 1);
      watchers.forEach((tell) => tell());
    };
  }, [key]);
}

function open(key: string): void {
  void import("./PageHelp").then(
    (part) => part.showHelp(key),
    () => undefined,
  );
}

/** Drawn on every page, unseen on one without help, so that nothing moves when a page names
 * its help. */
export function HelpButton(): JSX.Element {
  const [key, setKey] = useState(() => shown.at(-1));
  useEffect(() => {
    const tell = (): void => setKey(shown.at(-1));
    watchers.add(tell);
    tell();
    return () => void watchers.delete(tell);
  }, []);
  return (
    <button
      type="button"
      class="ot-help"
      aria-label={HELP_LABEL}
      disabled={key === undefined}
      onClick={() => key !== undefined && open(key)}
    >
      ?
    </button>
  );
}
