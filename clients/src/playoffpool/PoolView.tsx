/** The pool itself: the clubs and their chances, the best left at each position, and the
 * players to mark as taken. */
import { useState } from "preact/hooks";
import type { JSX } from "preact";

import type { PlayoffPoolOut, PoolPlayerOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { ClubLink } from "../site/ClubLink";
import { ClubLogo } from "../teams/ClubLogo";
import { PlayerPic } from "../ui/PlayerPic";
import { readTaken, writeTaken } from "./taken";
import { ASSUMES, bestLeft, clubLine, playerLine, POSITIONS, type Position } from "./words";

function Clubs({ pool }: { readonly pool: PlayoffPoolOut }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="pp-clubs">
      <h2 id="pp-clubs">Clubs</h2>
      <ul class="pp-clubs">
        {[...pool.clubs]
          .sort((a, b) => b.champion - a.champion)
          .map((club) => (
            <li key={club.team} data-out={club.out || undefined}>
              <ClubLink code={club.team}>
                <ClubLogo code={club.team} />
              </ClubLink>
              <span class="pp-club">
                <strong>{club.team}</strong> <span class="pp-seed">seed {club.seed}</span>
                <span class="pp-under">{clubLine(club)}</span>
              </span>
            </li>
          ))}
      </ul>
    </section>
  );
}

function Row(props: {
  readonly player: PoolPlayerOut;
  readonly taken: boolean;
  readonly onTake: () => void;
}): JSX.Element {
  const { player, taken } = props;
  const seen = {
    playerId: player.playerId,
    name: player.name,
    position: player.position,
    team: player.team,
  };
  return (
    <li class="pp-row" data-taken={taken || undefined}>
      <PlayerPic player={seen} source="sleeper" />
      <span class="pp-who">
        <strong>{player.name}</strong>
        {player.injury !== null && <span class="pp-hurt">{player.injury}</span>}
        <span class="pp-under">
          <span class="op-pos" data-pos={player.position}>
            {player.position}
          </span>{" "}
          {playerLine(player)}
        </span>
      </span>
      <span class="pp-points">
        {player.expected.toFixed(1)}
        <span class="ot-sr"> expected points</span>
      </span>
      <label class="pp-take">
        <input type="checkbox" checked={taken} onChange={props.onTake} />
        Taken<span class="ot-sr">: {player.name}</span>
      </label>
    </li>
  );
}

function BestLeft(props: {
  readonly players: readonly PoolPlayerOut[];
  readonly taken: ReadonlySet<string>;
}): JSX.Element | null {
  const best = bestLeft(props.players, props.taken);
  if (best.length === 0) return null;
  return (
    <section class="ots-card" aria-labelledby="pp-best">
      <h2 id="pp-best">Best left</h2>
      <ul class="pp-best">
        {best.map((p) => (
          <li key={p.position}>
            <PlayerPic player={p} source="sleeper" />
            <span class="pp-club">
              <strong>{p.name}</strong>
              <span class="pp-under">
                <span class="op-pos" data-pos={p.position}>
                  {p.position}
                </span>{" "}
                {p.team} · {p.expected.toFixed(1)}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function PoolView(props: {
  readonly pool: PlayoffPoolOut;
  readonly storage: TextStore;
}): JSX.Element {
  const { pool, storage } = props;
  const [position, setPosition] = useState<Position>("All");
  const [taken, setTaken] = useState(() => readTaken(storage, pool.season));
  const take = (id: string): void => {
    const next = new Set(taken);
    if (!next.delete(id)) next.add(id);
    writeTaken(storage, pool.season, next);
    setTaken(next);
  };
  const listed = pool.players.filter((p) => position === "All" || p.position === position);
  return (
    <>
      {pool.champion !== null && <p class="ots-status">{pool.champion} won the Super Bowl.</p>}
      <Clubs pool={pool} />
      {pool.status !== "over" && (
        <>
          <BestLeft players={pool.players} taken={taken} />
          <section class="ots-card" aria-labelledby="pp-players">
            <h2 id="pp-players">Expected points over the rest of the playoffs</h2>
            <div class="ot-seg pp-seg" role="group" aria-label="Position">
              {POSITIONS.map((p) => (
                <button
                  key={p}
                  type="button"
                  aria-pressed={p === position}
                  onClick={() => setPosition(p)}
                >
                  {p}
                </button>
              ))}
            </div>
            <ul class="pp-list">
              {listed.map((p) => (
                <Row
                  key={p.playerId}
                  player={p}
                  taken={taken.has(p.playerId)}
                  onTake={() => take(p.playerId)}
                />
              ))}
            </ul>
            <p class="ots-meaning">{ASSUMES}</p>
          </section>
        </>
      )}
    </>
  );
}
