/**
 * What the finder found past the first players of an auction's sheet (#1683).
 */
import { createContext } from "preact";
import { useContext, useEffect, useState } from "preact/hooks";

import type { AuctionOption } from "../core/api.gen";
import { FIND_FROM, type LookPast } from "../core/find-past";

/** How to ask the server, where this surface can. */
export const LookPastContext = createContext<LookPast | undefined>(undefined);

/** The server is asked this long after the last key. */
export const FIND_WAIT_MS = 300;

export type Past =
  | { readonly kind: "cannot" }
  | { readonly kind: "looking" }
  | { readonly kind: "failed" }
  | { readonly kind: "found"; readonly rows: readonly AuctionOption[] };

/** The answer for `name` against the sheet `version` stands for. Null when there is
 * nothing to ask. An answer that comes late, for another name or sheet, is dropped. */
export function useLookPast(name: string, version: string, needed: boolean): Past | null {
  const look = useContext(LookPastContext);
  const wanted = needed && name.trim().length >= FIND_FROM;
  const key = `${name.trim()}\n${version}`;
  const [answer, setAnswer] = useState<{ key: string; past: Past } | null>(null);
  useEffect(() => {
    if (!wanted || look === undefined) return undefined;
    let live = true;
    const timer = setTimeout(() => {
      void look(name.trim()).then((rows) => {
        const past: Past = rows === null ? { kind: "failed" } : { kind: "found", rows };
        if (live) setAnswer({ key, past });
      });
    }, FIND_WAIT_MS);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [look, wanted, key]);
  if (!wanted) return null;
  if (look === undefined) return { kind: "cannot" };
  return answer?.key === key ? answer.past : { kind: "looking" };
}
