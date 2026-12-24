/** The link from every "No ESPN league yet" text to the page that gives the extension
 * (`/app/extension/`). ESPN leagues are read only by the Chrome extension, on a computer. */
import type { JSX } from "preact";

import { EXTENSION_PAGE } from "../getext/load";

/** A short sentence with the link, for the end of a paragraph. */
export function GetExtension(props: { readonly brief?: boolean } = {}): JSX.Element {
  if (props.brief === true) {
    return (
      <>
        {" "}
        <a href={EXTENSION_PAGE}>Get the extension</a>.
      </>
    );
  }
  return (
    <>
      {" "}
      ESPN leagues are read by Handcuff's Chrome extension, which you install once on a computer.{" "}
      <a
        href={EXTENSION_PAGE}
        style={{ display: "inline-flex", minHeight: "44px", alignItems: "center" }}
      >
        Get the extension
      </a>
      .
    </>
  );
}
