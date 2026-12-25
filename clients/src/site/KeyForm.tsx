/**
 * The one access-key form every page outside the draft panel shows when the server says
 * it needs a key (`wrongKey`: a key was sent and turned away). The same words and button
 * everywhere; a page gives only what to do with the key. The extension's settings
 * keep their own, which also manage the saved key.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { BrowserFirst } from "../ui/BrowserFirst";
import {
  currentPath,
  googleStartHref,
  signInEnded,
  useAccountProbe,
  useProbeState,
} from "./account-probe";

/** What a page says where the sign-in ran out (#1550): the same words everywhere. */
export function EndedWords(props: { readonly more?: string }): JSX.Element {
  return (
    <p role="status">
      Your sign-in ended. Sign in again to carry on.
      {props.more}
    </p>
  );
}

/** Over a form that works signed out, for someone whose sign-in ran out. */
export function SignInRanOut(): JSX.Element | null {
  useProbeState(); // drawn again when the answer arrives; `signInEnded` is false until then
  return signInEnded() ? <EndedWords /> : null;
}

/** Google sign-in needs its cookie: say so rather than go round and come back signed out. */
export const NO_COOKIES =
  "Your browser blocks cookies, so Google sign-in can't work here. An access key works until " +
  "you close this page.";

/** Sign in with Google first, the access key folded under it. Used by every page that
 * offers both, the draft page's setup included. */
export function GoogleOrKey(props: {
  readonly href: string;
  /** Show the key field already open (a key was just turned away). */
  readonly open?: boolean;
  readonly children: JSX.Element | readonly JSX.Element[];
}): JSX.Element {
  return (
    <>
      <BrowserFirst href={props.href}>
        <a class="otd-google" href={props.href}>
          Sign in with Google
        </a>
      </BrowserFirst>
      <details class="otd-key" open={props.open === true ? true : undefined}>
        <summary>Use an access key instead</summary>
        {props.children}
      </details>
    </>
  );
}

export function KeyForm(props: {
  readonly wrongKey: boolean;
  readonly onKey: (key: string) => void;
  /** Inside the sign-in gate, which has its own words. */
  readonly bare?: boolean;
}): JSX.Element {
  const [value, setValue] = useState("");
  // The key form shows at once; Google's button joins it if and when the server says so.
  const probe = useAccountProbe();
  const google = probe?.google === true;
  const open = probe?.signup === "open";
  // It can sit far from the button that needs it, so bring it into view.
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    if (props.bare !== true) form.current?.scrollIntoView?.({ block: "center" });
  }, []);
  const field = (
    <label>
      Access key
      <input
        type="password"
        autocomplete="off"
        maxLength={512}
        value={value}
        onInput={(event) => setValue((event.target as HTMLInputElement).value)}
      />
    </label>
  );
  const wrong = props.wrongKey && (
    <p class="otd-problem" role="alert">
      That key didn't work. Check you copied all of it (it starts with otc_), or ask the person who
      invited you for a new one.
    </p>
  );
  return (
    <form
      ref={form}
      class="otd-setup"
      onSubmit={(event) => {
        event.preventDefault();
        const key = value.trim();
        if (key !== "") props.onKey(key);
      }}
    >
      {google ? (
        <>
          {props.bare !== true && (
            <p>
              {open || signInEnded()
                ? "Sign in to use this page."
                : "This page is open to invited users. Sign in with the Google account you were invited with."}
            </p>
          )}
          {!navigator.cookieEnabled && <p class="otd-problem">{NO_COOKIES}</p>}
          <GoogleOrKey href={googleStartHref(currentPath())} open={props.wrongKey}>
            <>
              {field}
              {wrong}
              <button type="submit">Use this key</button>
            </>
          </GoogleOrKey>
        </>
      ) : (
        <>
          {props.bare !== true && <p>This page is open to invited users. Enter your access key.</p>}
          {field}
          {wrong}
          <button type="submit">Use this key</button>
        </>
      )}
    </form>
  );
}
