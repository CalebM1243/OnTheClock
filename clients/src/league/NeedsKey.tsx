/**
 * The access-key form, for any tab that reads a league and is told it needs one: the
 * tab shows the form itself instead of sending the person to another tab. The page
 * provides what to do with the key (`KeyContext`); a tab shown on its own does nothing.
 */
import type { JSX } from "preact";
import { createContext } from "preact";
import { useContext } from "preact/hooks";

import { KeyForm } from "../site/KeyForm";

export const KeyContext = createContext<(key: string) => void>(() => undefined);

/** The form, for a tab whose own answer was "needs a key" (`wrongKey`: it was sent one). */
export function NeedsKey(props: { readonly wrongKey?: boolean }): JSX.Element {
  const onKey = useContext(KeyContext);
  return <KeyForm wrongKey={props.wrongKey === true} onKey={onKey} />;
}
