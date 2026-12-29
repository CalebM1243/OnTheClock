/** The auction's two screens, fetched when an auction is run: a snake draft never loads
 * them. */
import type { FunctionComponent, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AuctionRunProps } from "./AuctionRun";
import type { AuctionTvProps } from "./AuctionTv";

function later<P extends object>(load: () => Promise<FunctionComponent<P>>): FunctionComponent<P> {
  return function Later(props: P): JSX.Element | null {
    const [code, setCode] = useState<{ readonly View: FunctionComponent<P> } | null>(null);
    const [failed, setFailed] = useState(false);
    useEffect(() => {
      let live = true;
      if (failed) return undefined;
      load().then(
        (View) => live && setCode({ View }),
        () => live && setFailed(true),
      );
      return () => {
        live = false;
      };
    }, [failed]);
    if (code !== null) return <code.View {...props} />;
    if (!failed) return <p role="status">Setting up the auction…</p>;
    return (
      <p role="alert">
        The auction didn't load.{" "}
        <button type="button" class="ot-btn" onClick={() => setFailed(false)}>
          Try again
        </button>
      </p>
    );
  };
}

export const LazyAuctionRun = later<AuctionRunProps>(() =>
  import("./AuctionRun").then((m) => m.AuctionRun),
);
export const LazyAuctionTv = later<AuctionTvProps>(() =>
  import("./AuctionTv").then((m) => m.AuctionTv),
);
