/**
 * Around anything that leads to Google's sign-in: inside another app it says to open the
 * page in a browser instead (issue #1704), everywhere else it is `children` as they are.
 * The words are a script of their own (InAppNotice.tsx): hardly anyone needs them.
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { openedInApp } from "../site/in-app";

type Notice = typeof import("./InAppNotice");

export interface BrowserFirstProps {
  /** Where "Try signing in anyway" goes. */
  readonly href: string;
  /** In its place, where signing in is more than following a link (a form to submit). */
  readonly anyway?: JSX.Element | undefined;
  readonly children: ComponentChildren;
}

function Notice(props: BrowserFirstProps): JSX.Element | null {
  const [found, setFound] = useState<Notice | "lost" | null>(null);
  useEffect(() => {
    let live = true;
    void import("./InAppNotice").then(
      (part) => live && setFound(part),
      () => live && setFound("lost"),
    );
    return () => {
      live = false;
    };
  }, []);
  // The words didn't come: the sign-in as it was is better than an empty place.
  if (found === "lost") return <>{props.children}</>;
  if (found === null) return null;
  return <found.InAppNotice href={props.href} anyway={props.anyway} />;
}

export function BrowserFirst(props: BrowserFirstProps): JSX.Element {
  return openedInApp() ? <Notice {...props} /> : <>{props.children}</>;
}
