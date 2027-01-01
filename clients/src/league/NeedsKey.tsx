/**
 * The access-key form, for any tab that reads a league and is told it needs one: the
 * tab shows the form itself instead of sending the person to another tab. The page
 * provides what to do with the key (`KeyContext`); a tab shown on its own does nothing.
 */
import { Locked } from "../site/SignInGate";
import type { JSX } from "preact";
import { createContext } from "preact";
import { useContext } from "preact/hooks";

import { KeyForm } from "../site/KeyForm";

export const KeyContext = createContext<(key: string) => void>(() => undefined);

/** Set by the page: draws the sign-in gate instead of everything (none outside it). */
export const LockContext = createContext<((wrongKey: boolean) => void) | null>(null);

/** The form, for a tab whose own answer was "needs a key" (`wrongKey`: it was sent one).
 * `onKey`: for a part that is handed what to do with the key. */
export function NeedsKey(props: {
  readonly wrongKey?: boolean;
  readonly onKey?: (key: string) => void;
}): JSX.Element {
  const pageKey = useContext(KeyContext);
  const onKey = props.onKey ?? pageKey;
  const onLock = useContext(LockContext);
  if (onLock !== null) return <Locked wrongKey={props.wrongKey === true} onLock={onLock} />;
  return <KeyForm wrongKey={props.wrongKey === true} onKey={onKey} />;
}
