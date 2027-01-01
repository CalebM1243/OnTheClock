/** Where `SeeAlso` goes: fetched after the page, so no page carries the list to open. */
import type { ComponentType, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

/** How the League page offers its own pages: a name to show, `null` for a page this league
 * doesn't have, and the way to open one in place. */
export interface LeagueLinks {
  readonly label: (id: string) => string | null;
  readonly open: (id: string) => void;
  /** This league's season is over, whatever the date. */
  readonly over?: boolean;
}

interface Props {
  readonly view?: string | undefined;
  readonly league?: LeagueLinks | undefined;
}

type See = ComponentType<Props & { readonly address: string }>;

export function SeeAlsoSlot({ view, league }: Props): JSX.Element | null {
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
  const address = location.pathname.replace(/index\.html$/, "");
  return <See {...{ address, view, league }} />;
}
