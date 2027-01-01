/** The end of every "No ESPN league yet" text: the page that gives the extension
 * (`/app/extension/`), or, for an account the extension has signed in to, the one thing
 * left to do. ESPN leagues are read only by the Chrome extension, on a computer. */
import type { JSX } from "preact";

import { EXTENSION_PAGE } from "../getext/load";
import { useKnownProbe } from "../site/account-probe";
import { browserStore } from "../site/browser-store";
import { EXTENSION_NOTE } from "../site/signed-in-note";

export const OPEN_ON_COMPUTER = "Open your league on ESPN on the computer that has the extension.";

/** Whether this account has used the extension: what the server last said here, kept in
 * the browser so the page is right before the answer arrives. */
export function useHasExtension(): boolean {
  const probe = useKnownProbe();
  if (probe !== null) return probe.extension === true;
  try {
    return (browserStore().getItem?.(EXTENSION_NOTE) ?? "") !== "";
  } catch {
    return false;
  }
}

/** A short sentence with the link, for the end of a paragraph. */
export function GetExtension(props: {
  /** The sentence before it has already said what the extension is for: only the link. */
  readonly linkOnly?: boolean;
}): JSX.Element {
  const has = useHasExtension();
  if (has) return <> {OPEN_ON_COMPUTER}</>;
  return (
    <>
      {" "}
      {props.linkOnly === true
        ? null
        : "ESPN leagues are read by Handcuff's Chrome extension, which you install once on a computer. "}
      <a
        href={EXTENSION_PAGE}
        // Tall enough for a finger without pushing the lines of the paragraph apart.
        style={{ display: "inline-block", padding: "12px 0", margin: "-12px 0" }}
      >
        Get the extension
      </a>
    </>
  );
}
