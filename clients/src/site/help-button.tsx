/**
 * The round question mark beside a page's title. Its sheet (site/PageHelp.tsx) and every
 * page's words are loaded the first time one is opened.
 */
import type { JSX } from "preact";

export const HELP_LABEL = "How to read this page";

function open(key: string): void {
  void import("./PageHelp").then(
    (part) => part.showHelp(key),
    () => undefined,
  );
}

export function HelpButton(props: { readonly help: string }): JSX.Element {
  return (
    <button type="button" class="ot-help" aria-label={HELP_LABEL} onClick={() => open(props.help)}>
      ?
    </button>
  );
}
