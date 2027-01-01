/** "Is this the same person?": notes from before the league's teams changed, each asked
 * about once (#3047). Until the answer nothing is lost. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { MateQuestion } from "../core/api.gen";
import { Said } from "./MateNote";
import type { Mates } from "./use-mates";

interface Team {
  readonly managerId: string;
  readonly name: string;
}

export function Questions(props: {
  readonly mates: Mates;
  readonly teams: readonly Team[];
}): JSX.Element | null {
  const { mates, teams } = props;
  if (mates.questions.length === 0) return null;
  return (
    <section class="ots-card omn-asked" aria-labelledby="omn-asked">
      <h2 id="omn-asked">Whose notes are these now?</h2>
      <p class="otl-note">The teams in your league have changed since you wrote them.</p>
      <ul>
        {mates.questions.map((one) => (
          <Question key={one.id} one={one} mates={mates} teams={teams} />
        ))}
      </ul>
    </section>
  );
}

function Question(props: {
  readonly one: MateQuestion;
  readonly mates: Mates;
  readonly teams: readonly Team[];
}): JSX.Element {
  const { one, mates } = props;
  // A team that shows this very note is free; one with a note of its own is not.
  const guesses = new Set(mates.questions.map((q) => q.managerId));
  const free = props.teams.filter(
    (t) => guesses.has(t.managerId) || mates.notes?.has(t.managerId) !== true,
  );
  const [chosen, setChosen] = useState(
    free.some((t) => t.managerId === one.managerId) ? (one.managerId ?? "") : "",
  );
  const [busy, setBusy] = useState(false);
  const [wrong, setWrong] = useState("");
  const answer = async (managerId: string | null): Promise<void> => {
    const name = free.find((t) => t.managerId === managerId)?.name ?? "";
    setBusy(true);
    const said = await mates.answer(one.id, managerId, name);
    // On success this question is gone from the list.
    setBusy(false);
    setWrong(said);
  };
  return (
    <li class="omn">
      <h3>{one.name}</h3>
      <Said note={one} />
      <label>
        Their team now{" "}
        <select value={chosen} onChange={(event) => setChosen(event.currentTarget.value)}>
          <option value="">Choose a team</option>
          {free.map((team) => (
            <option key={team.managerId} value={team.managerId}>
              {team.name}
            </option>
          ))}
        </select>
      </label>
      {wrong !== "" && <p role="alert">{wrong}</p>}
      <div class="omn-buttons">
        <button
          type="button"
          class="ot-btn"
          disabled={busy || chosen === ""}
          onClick={() => void answer(chosen)}
        >
          Keep the note
        </button>
        <button type="button" class="ot-btn" disabled={busy} onClick={() => void answer(null)}>
          They left, delete it
        </button>
      </div>
    </li>
  );
}
