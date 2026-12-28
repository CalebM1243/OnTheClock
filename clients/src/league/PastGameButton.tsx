/** "Both lineups" under a finished game: opens it in place. The page's code (PastGame.tsx) is
 * fetched the first time one is opened. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { BOTH_LABEL } from "./both";
import { Loading } from "./Loading";
import type { PastGameProps } from "./PastGame";
import { useShort } from "./two-columns";

type Code = typeof import("./PastGame");

function PastGameLater(props: PastGameProps): JSX.Element {
  const [code, setCode] = useState<Code | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    import("./PastGame").then(
      (loaded) => live && setCode(loaded),
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, []);
  if (failed)
    return (
      <p class="otd-problem" role="alert">
        Couldn't load both lineups. Reload and try again.
      </p>
    );
  return code === null ? <Loading>Reading both lineups…</Loading> : <code.PastGame {...props} />;
}

export function PastGameButton(props: PastGameProps): JSX.Element {
  const { game, mine } = props;
  const short = useShort();
  // Your own game is open to start with where there is room for it.
  const [open, setOpen] = useState(
    () => !short && (game.first.team === mine || game.second.team === mine),
  );
  return (
    <>
      <button
        type="button"
        class="otl-refresh otw-open"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {BOTH_LABEL}
        <span class="ot-sr">
          , {game.first.name} and {game.second.name}
        </span>
      </button>
      {open && <PastGameLater {...props} />}
    </>
  );
}
