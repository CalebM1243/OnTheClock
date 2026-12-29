/** What a wide list of players says beside each name (#2806): his bye, the chance he is
 * still there at the person's next turn, and their star. All from what the page holds. */
import type { JSX } from "preact";
import { useContext } from "preact/hooks";

import { byeOf } from "../core/byes";
import { percent } from "../core/format";
import { bareId } from "../core/player-id";
import { chanceLevel } from "../ui/Panel";
import { ByesContext } from "../ui/MyTeam";
import { Star } from "../ui/tags";
import type { PracticePlayer } from "./load";
import type { Chances } from "./session";

export interface Columns {
  readonly season: string | null;
  /** Null where there is no chance to show: an auction, advice hidden, none worked out. */
  readonly chances: Chances | null;
  /** The figures are from an earlier board: shown dimmed until the new ones come. */
  readonly stale: boolean;
}

export function useBye(columns: Columns | undefined): (club: string | null) => number | null {
  const byes = useContext(ByesContext);
  return (club) => (columns?.season ? byeOf(byes, columns.season, club) : null);
}

/** The one head row over the columns; each cell says its own words to a screen reader. */
export function ColumnHead({ columns }: { readonly columns: Columns }): JSX.Element {
  return (
    <div class="otp-head-row" aria-hidden="true">
      <span class="otp-head-name">Player</span>
      <span class="otp-bye">Bye</span>
      {columns.chances === null ? null : (
        <span class="otp-there">There at {columns.chances.label}</span>
      )}
      <span class="otp-head-star" />
      <span class="otp-head-act" />
    </div>
  );
}

function There(props: {
  readonly chances: Chances;
  readonly stale: boolean;
  readonly playerId: string;
}): JSX.Element {
  const { chances } = props;
  const chance = chances.byId.get(bareId(props.playerId)) ?? null;
  const said = `There at ${chances.label}: ${chance === null ? "unknown" : percent(chance)}`;
  return (
    <span
      class="otp-there num"
      data-level={chance === null ? undefined : chanceLevel(chance)}
      data-stale={props.stale ? "" : undefined}
    >
      <span class="otp-sr">{said}</span>
      <span aria-hidden="true">{chance === null ? "–" : percent(chance)}</span>
      {chance === null ? null : (
        <span class="otp-bar" aria-hidden="true">
          <i style={{ width: `${Math.round(chance * 100)}%` }} />
        </span>
      )}
    </span>
  );
}

export function Cells(props: {
  readonly columns: Columns;
  readonly player: PracticePlayer;
  readonly bye: number | null;
}): JSX.Element {
  const { columns, player, bye } = props;
  return (
    <>
      <span class="otp-bye num">
        <span class="otp-sr">{`Bye week: ${bye ?? "unknown"}`}</span>
        <span aria-hidden="true">{bye ?? "–"}</span>
      </span>
      {columns.chances === null ? null : (
        <There chances={columns.chances} stale={columns.stale} playerId={player.playerId} />
      )}
      <Star playerId={player.playerId} name={player.name} />
    </>
  );
}
