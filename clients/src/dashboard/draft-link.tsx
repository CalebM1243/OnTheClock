/** A shared draft link (`/app/?draft=…`) opened by someone who isn't signed in shows the
 * site's sign-in screen, not the draft page's own "not signed in" header (#1382). Signing
 * in comes back to the same draft. */
import type { ComponentChildren, JSX } from "preact";
import { useState } from "preact/hooks";

import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SIGNED_IN_HINT } from "./front/stranger";
import { followed, loadRemembered, saveRemembered, type TextStore } from "./remembered";

/** The draft the address names, if this visitor has no way in saved: no key, and no
 * sign-in seen in this browser (someone who was signed in once keeps the draft page,
 * which says so itself). Puts the draft's plain id in the address, so that signing in
 * can come back to it. */
export function strangersDraft(store: TextStore, address: URL): string | null {
  const named = followed((address.searchParams.get("draft") ?? "").trim());
  if (named === null || loadRemembered(store).token !== "") return null;
  try {
    if ((store.getItem(SIGNED_IN_HINT) ?? "") !== "") return null;
  } catch {
    // Blocked storage has nothing saved.
  }
  address.searchParams.set("draft", named);
  return named;
}

/** `children` (the draft page) once the visitor has a way in; the sign-in screen before. */
export function DraftLink(props: {
  readonly store: TextStore;
  readonly draftId: string;
  readonly children: ComponentChildren;
}): JSX.Element {
  const [key, setKey] = useState("");
  const out = useSignedOut(key, false);
  if (!out) return <>{props.children}</>;
  const enter = (token: string): void => {
    saveRemembered(props.store, { ...loadRemembered(props.store), token, draftId: props.draftId });
    setKey(token);
  };
  return <SignInPage page="panel" wrongKey={false} onKey={enter} />;
}
