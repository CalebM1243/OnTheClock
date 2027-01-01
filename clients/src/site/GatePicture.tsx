/** The picture behind a sign-in card (issue #2532), fetched only when a gate is drawn, so
 * it adds next to nothing to any page's first load. Unfetched or failed, the door stays. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { GatedPage } from "./SignInGate";

type Body = (typeof import("./gate-picture-body"))["default"];

export function GatePicture(props: {
  readonly page: GatedPage;
  /** A person whose sign-in ended knows the page already. */
  readonly ended: boolean;
}): JSX.Element | null {
  const [body, setBody] = useState<{ readonly draw: Body } | null>(null);
  useEffect(() => {
    let live = true;
    if (!props.ended) {
      void import("./gate-picture-body").then(
        (found) => {
          if (live) setBody({ draw: found.default });
        },
        () => undefined,
      );
    }
    return () => {
      live = false;
    };
  }, [props.ended]);
  return body === null || props.ended ? null : <body.draw page={props.page} />;
}
