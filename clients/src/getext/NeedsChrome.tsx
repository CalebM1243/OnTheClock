/**
 * Said in Safari or Firefox on a computer, before anything is downloaded: the extension is
 * for Chrome, and here is the link to open there. Copied, not shared: the share sheet would
 * send it to another device.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { shareLink, type ShareDeps } from "./load";

export function NeedsChrome(props: {
  readonly url: string;
  readonly copy: ShareDeps["copy"] | undefined;
  readonly class: string;
}): JSX.Element {
  const [said, setSaid] = useState("");
  return (
    <div class={props.class} role="group" aria-label="You need Chrome">
      <p>
        <strong>This needs Chrome.</strong> Open this page in Chrome on this computer, then follow
        the steps.
      </p>
      <button
        type="button"
        class="ot-btn"
        data-kind="primary"
        onClick={() => {
          void shareLink({ url: props.url, copy: props.copy, where: "in Chrome" }).then(setSaid);
        }}
      >
        Copy the link
      </button>
      <p class="otl-start-said" role="status">
        {said}
      </p>
    </div>
  );
}
