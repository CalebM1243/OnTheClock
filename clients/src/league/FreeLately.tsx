/**
 * What an opened free player's row says of his games (issue #2953): the last three, and this
 * week's game with his expected points. Asked of the player view when the row opens and not
 * before, once a visit; fetched with `import()`, so the list alone never loads it.
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { FreePlayerOut } from "../core/api.gen";
import { LastGames } from "../player/LastGames";
import { loadPlayer, type LoadedPlayer, type PlayerPlace } from "../player/load";
import { factsOf } from "../player/peek-read";
import { useOpenPlayer } from "../player/Tap";
import { meetsOf } from "./Meets";
import { dayAndTime } from "./move-row";

/** Good answers of this visit, by key, league and player. */
const seen = new Map<string, LoadedPlayer>();

export function forgetLately(): void {
  seen.clear();
}

const keyOf = (place: PlayerPlace, playerId: string): string =>
  `${place.token} ${place.platform} ${place.serverUrl} ${playerId}`;

/** The player view's answer, and a way to ask again. */
function useView(place: PlayerPlace, playerId: string) {
  const key = keyOf(place, playerId);
  const [loaded, setLoaded] = useState<LoadedPlayer | null>(() => seen.get(key) ?? null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (seen.has(key)) return;
    let live = true;
    void loadPlayer(place, playerId, undefined, true).then((answer) => {
      if (answer.kind !== "problem") seen.set(key, answer);
      if (live) setLoaded(answer);
    });
    return () => {
      live = false;
    };
  }, [key, attempt]);
  const again = (): void => {
    setLoaded(null);
    setAttempt((n) => n + 1);
  };
  return { loaded, again };
}

/** "at DAL ▲3rd · Sun 12:00 PM" from the row where it names the game, else the view's. */
function game(row: FreePlayerOut, said: string | null): ComponentChildren {
  const meets = meetsOf({ ...row.player, meets: row.meets });
  if (meets === undefined || row.state === "bye") return said;
  return (
    <>
      {meets}
      {row.kickoff && ` · ${dayAndTime(row.kickoff)}`}
    </>
  );
}

function Games(props: {
  readonly row: FreePlayerOut;
  readonly loaded: LoadedPlayer;
  readonly onAgain: () => void;
}): JSX.Element {
  const { loaded, row } = props;
  if (loaded.kind === "problem") {
    return (
      <p>
        His games couldn't be read.{" "}
        <button type="button" class="otl-lately-again" onClick={props.onAgain}>
          Try again
        </button>
      </p>
    );
  }
  if (loaded.kind === "none") return <p>{loaded.message}</p>;
  const facts = factsOf(loaded.view, dayAndTime);
  const when = game(row, facts.game);
  return (
    <>
      {facts.last.length === 0 ? <p>No games yet this season.</p> : <LastGames last={facts.last} />}
      {when !== null && (
        <p>
          This week: {when}
          {facts.expected !== null && `, ${facts.expected.toFixed(1)} expected`}
        </p>
      )}
    </>
  );
}

function FullPage({ row }: { readonly row: FreePlayerOut }): JSX.Element | null {
  const open = useOpenPlayer();
  if (open === null) return null;
  return (
    <button
      type="button"
      class="ot-btn otl-lately-full"
      aria-haspopup="dialog"
      onClick={(e) => void open(row.player, e.currentTarget)}
    >
      Full player page
    </button>
  );
}

/** `children`: what stands between his games and the button ("Drop someone else"). */
export default function FreeLately(props: {
  readonly place: PlayerPlace;
  readonly row: FreePlayerOut;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { row } = props;
  const { loaded, again } = useView(props.place, row.player.playerId);
  return (
    <>
      <div class="otl-lately" aria-live="polite" aria-busy={loaded === null}>
        {loaded === null ? (
          <p>Reading his games…</p>
        ) : (
          <Games row={row} loaded={loaded} onAgain={again} />
        )}
      </div>
      {props.children}
      <FullPage row={row} />
    </>
  );
}
