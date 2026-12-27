/**
 * Whether the hand-off sheet is open (HandOff.tsx, issue #2003), and for how long after it
 * the league must be read fresh. The sheet itself is a script of its own.
 */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import { part } from "../site/later";

/** After the sheet opens, how long reads go past every kept copy: a copy made before the
 * moves must not bring the old advice back. */
export const FRESH_MS = 10 * 60_000;

const sheet = part(
  "handoff",
  () => import("./HandOff"),
  () => "",
  <span />,
  "handoff",
);

/** Brings the sheet's script: tests wait for it. */
export const loadHandOff = sheet.load;

export type HandParts = typeof import("./HandOff");

export function HandPart(props: { readonly show: (parts: HandParts) => JSX.Element }): JSX.Element {
  const got = sheet.useIt("the moves");
  return got.here === null ? got.wait : props.show(got.here);
}

export interface Hand {
  readonly open: boolean;
  readonly show: () => void;
  readonly close: () => void;
  /** Whether a read now should go past kept copies. Safe to call from a read. */
  readonly fresh: () => boolean;
}

/** `key`: the league shown. Another one starts shut, with nothing read fresh. */
export function useHandOff(key: string, now: () => number): Hand {
  const [shown, setShown] = useState<string | null>(null);
  const until = useRef<{ readonly key: string; readonly at: number } | null>(null);
  return {
    open: shown === key,
    show: () => {
      until.current = { key, at: now() + FRESH_MS };
      setShown(key);
    },
    close: () => setShown(null),
    fresh: () => until.current?.key === key && now() < until.current.at,
  };
}
