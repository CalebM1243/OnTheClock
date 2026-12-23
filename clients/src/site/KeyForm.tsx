/**
 * The one access-key form every page outside the draft panel shows when the server says
 * it needs a key (`wrongKey`: a key was sent and turned away). The same words and button
 * everywhere; a page gives only what to do with the key. The account page and the
 * extension's settings keep their own, which also manage the saved key.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

export function KeyForm(props: {
  readonly wrongKey: boolean;
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const [value, setValue] = useState("");
  // It can sit far from the button that needs it, so bring it into view.
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => form.current?.scrollIntoView?.({ block: "center" }), []);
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
      <p>This page is open to invited users. Enter your access key.</p>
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
      {props.wrongKey && (
        <p class="otd-problem" role="alert">
          That key didn't work. Check you copied all of it (it starts with otc_), or ask the person
          who invited you for a new one.
        </p>
      )}
      <button type="submit">Use this key</button>
    </form>
  );
}
