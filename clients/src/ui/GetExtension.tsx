/** The link from every "No ESPN league yet" text to the page that gives the extension
 * (`/app/extension/`). ESPN leagues are read only by the Chrome extension, on a computer. */
import type { JSX } from "preact";

import { EXTENSION_PAGE } from "../getext/load";

/** A short sentence with the link, for the end of a paragraph. */
export function GetExtension(props: {
  /** The sentence before it has already said what the extension is for: only the link. */
  readonly linkOnly?: boolean;
}): JSX.Element {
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
