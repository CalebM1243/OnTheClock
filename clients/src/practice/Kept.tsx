/** The league's kept players, as its practice draft will have them (#2111). */
import type { JSX } from "preact";
import { Pos } from "../ui/words";
import type { KeptPlayer, Team } from "./load";

/** "Kept players: 9 of your league's are in." */
function said(count: number, without: boolean): string {
  if (without) return "Kept players are left in the draft.";
  return `Kept players: ${count} of your league's ${count === 1 ? "is" : "are"} in.`;
}

/** Whose he is and what he costs. */
function cost(one: KeptPlayer, teams: readonly Team[], mine: string | null): string {
  const whose =
    one.teamId === mine ? "Yours" : (teams.find((t) => t.teamId === one.teamId)?.name ?? "");
  const round = typeof one.round === "number" ? `round ${one.round}` : "no pick";
  return whose === "" ? round : `${whose}, ${round}`;
}

export function KeptPlayers(props: {
  readonly kept: readonly KeptPlayer[];
  readonly teams: readonly Team[];
  readonly mine: string | null;
  readonly without: boolean;
  readonly onWithout: (without: boolean) => void;
}): JSX.Element | null {
  const { kept, teams, mine, without } = props;
  if (kept.length === 0) return null;
  // The person's own first; the rest stay round by round.
  const listed = [...kept].sort((a, b) => Number(b.teamId === mine) - Number(a.teamId === mine));
  return (
    <div class="otp-kept">
      <p class="otp-note" role="status">
        {said(kept.length, without)}
      </p>
      {without ? null : (
        <details>
          <summary>See who they are</summary>
          <ul>
            {listed.map((one) => (
              <li key={`${one.teamId} ${one.name}`}>
                <Pos position={one.position} />
                <b>{one.name}</b>
                <span>{cost(one, teams, mine)}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      <label>
        <input
          type="checkbox"
          checked={without}
          onChange={(event) => props.onWithout(event.currentTarget.checked)}
        />
        Practice without them
      </label>
    </div>
  );
}
