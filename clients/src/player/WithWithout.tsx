/** The inside of the player view's "With and without" fold: fetched when it is opened. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PlayerSplits } from "../core/api.gen";
import { loadSplits, type Read, type SplitsPlace } from "../with-without/load";
import { homeAway, Teammates } from "../with-without/Rows";
import { SPLIT_CSS } from "../with-without/styles";

export const NOBODY = "No teammate of his has missed enough of his games to compare.";

function Found(props: { readonly found: PlayerSplits; readonly platform: string }): JSX.Element {
  const { found } = props;
  if (found.closed !== null) return <p class="otsp-note">{found.closed}</p>;
  const home = homeAway(found);
  return (
    <>
      {found.teammates.length === 0 ? (
        <p class="otsp-note">{NOBODY}</p>
      ) : (
        <Teammates splits={found} platform={props.platform} />
      )}
      {home !== "" && <p class="otsp-note">{home}</p>}
    </>
  );
}

export function WithWithout(props: {
  readonly at: SplitsPlace;
  readonly playerId: string;
}): JSX.Element {
  const [loaded, setLoaded] = useState<Read<PlayerSplits> | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadSplits(props.at, props.playerId).then((got) => {
      if (live) setLoaded(got);
    });
    return () => {
      live = false;
    };
  }, [props.playerId, props.at.leagueId, props.at.platform, attempt]);
  if (loaded === null) return <p role="status">Reading his games…</p>;
  if ("problem" in loaded) {
    return (
      <p class="otv-note" role="status">
        {loaded.problem}{" "}
        <button type="button" class="ot-btn" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      </p>
    );
  }
  // Ids are the league's own only where a league was asked.
  const platform = props.at.leagueId === "" ? "sleeper" : props.at.platform;
  return (
    <>
      <style>{SPLIT_CSS}</style>
      <Found found={loaded.found} platform={platform} />
    </>
  );
}
