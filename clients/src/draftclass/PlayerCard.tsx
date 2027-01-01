/** One man of the class: his size, his pick, each test against earlier players, and three
 * earlier players built like him. */
import { Fragment, type JSX } from "preact";

import type { ClassPlayer } from "../core/api.gen";
import { Tap, TapName } from "../player/Tap";
import { PlayerPic } from "../ui/PlayerPic";
import {
  becameWords,
  beaten,
  clubCode,
  initials,
  ordinal,
  pickedWords,
  sizeWords,
  testWords,
  TESTS,
} from "./words";

function Tests({ player }: { readonly player: ClassPlayer }): JSX.Element {
  if (player.tests.length === 0) return <p class="odc-none">No combine tests: didn&apos;t run.</p>;
  return (
    <dl class="odc-tests">
      {player.tests.map((test) => (
        <div key={test.test}>
          <dt>
            <span aria-hidden="true">{TESTS[test.test]?.short ?? test.test}</span>
            <span class="ot-sr">{TESTS[test.test]?.name ?? test.test}</span>
          </dt>
          <dd>
            <b>{testWords(test)}</b>
            {test.betterThan !== null && (
              <span class="odc-beat">
                <span class="odc-bar" aria-hidden="true">
                  <i style={{ width: `${test.betterThan}%` }} />
                </span>
                <span aria-hidden="true">{ordinal(test.betterThan)}</span>
                <span class="ot-sr">{beaten(test, player.position)}</span>
              </span>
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
  const man = listed(player.sleeperId, player.name, player);
  return <Tap player={man} pic={<PlayerPic player={man} source="sleeper" />} />;
}

/** A man Sleeper's list holds, as the player view asks for him. */
const listed = (
  playerId: string,
  name: string,
  of: { readonly position: string; readonly club: string | null },
) => ({
  playerId,
  name,
  position: of.position,
  team: clubCode(of.club),
  bySleeperId: true,
});

/** His name, which opens his player view where Sleeper's list holds him. */
function Name(props: {
  readonly id: string | null | undefined;
  readonly name: string;
  readonly of: ClassPlayer;
  /** His face beside it is the button already. */
  readonly beside?: boolean;
}): JSX.Element {
  const { id, name, of, beside = false } = props;
  if (!id) return <>{name}</>;
  return <TapName player={listed(id, name, of)} beside={beside} />;
}

function AlsoThere({ player }: { readonly player: ClassPlayer }): JSX.Element | null {
  const names = player.teammates ?? [];
  if (names.length === 0) return null;
  return (
    <p class="odc-also">
      Also there now:{" "}
      {names.map((name, i) => (
        <Fragment key={name}>
          {i > 0 && ", "}
          <Name id={player.teammateIds?.[i]} name={name} of={player} />
        </Fragment>
      ))}
    </p>
  );
}

export function PlayerCard({ player }: { readonly player: ClassPlayer }): JSX.Element {
  return (
    <li class="ots-card odc-card">
      <div class="odc-who ot-taps">
        <Face player={player} />
        <div>
          <h3>
            <Name id={player.sleeperId} name={player.name} of={player} beside />
          </h3>
          <p class="odc-picked">
            {player.position} · {pickedWords(player)}
          </p>
          <p>{[player.college, sizeWords(player)].filter(Boolean).join(" · ")}</p>
        </div>
      </div>
      <Tests player={player} />
      <AlsoThere player={player} />
      {player.alike.length > 0 && (
        <details class="odc-alike">
          <summary>Built like</summary>
          <ul aria-label={`Players built like ${player.name}`}>
            {player.alike.map((a) => (
              <li key={`${a.name} ${a.year}`}>
                <b>
                  {/* An earlier man's club then, not now: the view takes him by his id. */}
                  <Name id={a.sleeperId} name={a.name} of={{ ...player, club: a.club }} />
                </b>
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
