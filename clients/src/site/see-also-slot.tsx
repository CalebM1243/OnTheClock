/** Where `SeeAlso` goes: fetched after the page, so no page carries the list to open. */
import type { ComponentType, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

type See = ComponentType<{ readonly address: string }>;

export function SeeAlsoSlot(): JSX.Element | null {
  const [See, setSee] = useState<See | null>(null);
  useEffect(() => {
    let gone = false;
    import("./SeeAlso").then(
      (m) => {
        if (!gone) setSee(() => m.SeeAlso);
      },
      () => undefined, // Without it the page is whole.
    );
    return () => {
      gone = true;
    };
  }, []);
  if (See === null || typeof location === "undefined") return null;
  return <See address={location.pathname.replace(/index\.html$/, "")} />;
}
