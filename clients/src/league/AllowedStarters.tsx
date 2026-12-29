/** The top of "What defenses give up" (#2746): my starters this week, each with what the
 * defense he meets has given up to his position. It describes; it never says who to start. */
import type { JSX } from "preact";

import type { AllowedOut, DefenseOut, LineupPlayerOut } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { Tap } from "../player/Tap";
import { ClubLink } from "../site/ClubLink";
import { ClubLogo } from "../teams/ClubLogo";
import { CLUBS } from "../teams/clubs";
import { aGame } from "./allowed-words";
import { Pic } from "./pics";

const clubName = (code: string): string => CLUBS.find((c) => c.code === code)?.name ?? code;

export function Club(props: { readonly code: string }): JSX.Element {
  return (
    <ClubLink code={props.code}>
      <span class="otl-allowed-club">
        <ClubLogo code={props.code} />
        <span>{clubName(props.code)}</span>
      </span>
    </ClubLink>
  );
}

/** Where a figure sits in its column: from the least given up to the most, with the
 * league's middle marked. The words beside it say the same. */
function Bar(props: { readonly row: DefenseOut; readonly column: readonly DefenseOut[] }) {
  const figures = props.column.map((row) => row.perGame).sort((a, b) => a - b);
  const low = figures[0] ?? 0;
  const span = (figures.at(-1) ?? 0) - low;
  const at = (value: number): number => (span > 0 ? (100 * (value - low)) / span : 100);
  const half = Math.floor(figures.length / 2);
  const middle = ((figures[half] ?? 0) + (figures[figures.length - 1 - half] ?? 0)) / 2;
  return (
    <span class="otl-allowed-bar" aria-hidden="true">
      <i style={{ width: `${Math.max(at(props.row.perGame), 3)}%` }} />
      <em style={{ left: `${at(middle)}%` }} />
    </span>
  );
}

type Position = AllowedOut["positions"][number];

function Meets(props: {
  readonly opponent: string | undefined;
  readonly position: Position;
}): JSX.Element {
  const { opponent, position } = props;
  if (opponent === undefined) return <p>On a bye</p>;
  const row = position.defenses.find((one) => one.team === opponent);
  return (
    <>
      <p class="otl-allowed-meets">
        vs <Club code={opponent} />
      </p>
      {row === undefined ? (
        <p>No figure for this defense yet.</p>
      ) : (
        <>
          <p>
            <b>{aGame(row)}</b>, {ordinal(row.place)} of {position.defenses.length} against{" "}
            {position.position}
          </p>
          <Bar row={row} column={position.defenses} />
        </>
      )}
    </>
  );
}

/** In the lineup's order. A defense or a player without a column has nothing to show. */
export function AllowedStarters(props: {
  readonly found: AllowedOut;
  readonly starters: readonly LineupPlayerOut[];
}): JSX.Element | null {
  const { found } = props;
  const shown = props.starters.flatMap((player) => {
    const position = found.positions.find((p) => p.position === player.position);
    return position === undefined || player.team === null ? [] : [{ player, position }];
  });
  if (shown.length === 0 || Object.keys(found.opponents).length === 0) return null;
  return (
    <>
      <h3>Your starters this week</h3>
      <ul class="otl-allowed-starters">
        {shown.map(({ player, position }) => (
          <li key={player.playerId}>
            {/* The picture is the button; its press covers the name beside it too. */}
            <div class="otl-allowed-who ot-taps">
              <Tap player={player} pic={<Pic player={player} />} />
              <strong>{player.name}</strong>
            </div>
            <Meets opponent={found.opponents[player.team ?? ""]} position={position} />
          </li>
        ))}
      </ul>
    </>
  );
}
