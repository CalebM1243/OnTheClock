/** The answer: who gets more, and a row for each player. */
import type { JSX } from "preact";

import type { CheckedPlayer, TradeCheckOut } from "../core/api.gen";
import { PlayerCell } from "../ui/PlayerPic";
import { verdict } from "./load";

function Rows(props: {
  readonly title: string;
  readonly players: readonly CheckedPlayer[];
}): JSX.Element {
  return (
    <div>
      <h3>{props.title}</h3>
      <ul class="ottc-rows ot-keeps">
        {props.players.map((p) => (
          <li key={p.playerId}>
            <PlayerCell source="sleeper" player={p} />
            <span class="ottc-worth">
              {p.injury !== null && <small>{p.injury}</small>}
              <strong>{p.worth.toFixed(1)}</strong>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Answer(props: { readonly answer: TradeCheckOut }): JSX.Element {
  const { answer } = props;
  const weeks = answer.weeksCounted === 1 ? "this week" : `the next ${answer.weeksCounted} weeks`;
  return (
    <div class="ottc-answer">
      <p class="ottc-verdict">{verdict(answer.change, answer.weeksCounted)}</p>
      <p class="otl-note">
        {answer.withTeam
          ? `${answer.change.toFixed(1)} points to your best lineup over ${weeks}.`
          : `Points above a free player at the position, over ${weeks}.`}
      </p>
      {answer.dropped.length > 0 && (
        <p class="otl-note">You would have to drop {answer.dropped.join(", ")}.</p>
      )}
      {answer.notes.map((note) => (
        <p key={note} class="otl-note">
          {note}
        </p>
      ))}
      <div class="ottc-two">
        <Rows title="You give" players={answer.give} />
        <Rows title="You get" players={answer.get} />
      </div>
    </div>
  );
}
