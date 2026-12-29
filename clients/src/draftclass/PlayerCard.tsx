/** One man of the class: his size, his pick, each test against earlier players, and three
 * earlier players built like him. */
import type { JSX } from "preact";

import type { ClassPlayer } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { PlayerPic } from "../ui/PlayerPic";
import {
  becameWords,
  beaten,
  clubCode,
  initials,
  pickedWords,
  sizeWords,
  teammateWords,
  testWords,
  TESTS,
} from "./words";

function Tests({ player }: { readonly player: ClassPlayer }): JSX.Element {
  if (player.tests.length === 0) return <p class="odc-none">No combine tests: didn&apos;t run.</p>;
  return (
    <dl class="odc-tests">
      {player.tests.map((test) => (
        <div key={test.test}>
          <dt>{TESTS[test.test]?.name ?? test.test}</dt>
          <dd>
            <b>{testWords(test)}</b>
            {test.betterThan !== null && (
              <>
                <span class="odc-bar" aria-hidden="true">
                  <i style={{ width: `${test.betterThan}%` }} />
                </span>
                <span>{beaten(test, player.position)}</span>
              </>
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** His face, which opens his player view, where Sleeper's list holds him; else initials. */
function Face({ player }: { readonly player: ClassPlayer }): JSX.Element {
  // An older kept answer can lack the id.
  if (!player.sleeperId) {
    return (
      <span class="odc-disc" aria-hidden="true">
        {initials(player.name)}
      </span>
    );
  }
  const man = {
    playerId: player.sleeperId,
    name: player.name,
    position: player.position,
    team: clubCode(player.club),
  };
  return (
    <Tap player={{ ...man, bySleeperId: true }} pic={<PlayerPic player={man} source="sleeper" />} />
  );
}

export function PlayerCard({ player }: { readonly player: ClassPlayer }): JSX.Element {
  return (
    <li class="ots-card odc-card">
      <div class="odc-who">
        <Face player={player} />
        <div>
          <h3>{player.name}</h3>
          <p>{[player.college, sizeWords(player)].filter(Boolean).join(" · ")}</p>
          <p class="odc-picked">{pickedWords(player)}</p>
          {(player.teammates ?? []).length > 0 && <p>{teammateWords(player)}</p>}
        </div>
      </div>
      <Tests player={player} />
      {player.alike.length > 0 && (
        <details class="odc-alike">
          <summary>Players built like {player.name}</summary>
          <ul>
            {player.alike.map((a) => (
              <li key={`${a.name} ${a.year}`}>
                <b>{a.name}</b>
                <span>
                  {a.year} · {pickedWords(a)}
                </span>
                <span>{becameWords(a)}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </li>
  );
}
