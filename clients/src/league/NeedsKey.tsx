/**
 * The access-key form, for any tab that reads a league and is told it needs one: the
 * tab shows the form itself instead of sending the person to another tab. The page
 * provides what to do with the key (`KeyContext`); a tab shown on its own does nothing.
 */
import type { JSX } from "preact";
import { createContext } from "preact";
import { useContext, useState } from "preact/hooks";

export const KeyContext = createContext<(key: string) => void>(() => undefined);

/** The form, for a tab whose own answer was "needs a key" (`wrongKey`: it was sent one). */
export function NeedsKey(props: { readonly wrongKey?: boolean }): JSX.Element {
  const onKey = useContext(KeyContext);
  return <KeyForm wrongKey={props.wrongKey === true} onKey={onKey} />;
}

export function KeyForm(props: {
  readonly wrongKey: boolean;
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const [value, setValue] = useState("");
  return (
    <form
      class="otd-setup"
      onSubmit={(event) => {
        event.preventDefault();
        const key = value.trim();
        if (key !== "") props.onKey(key);
      }}
    >
      <p>Waiver advice is open to invited users. Enter your access key.</p>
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
