/** Which league an answer in search is about, and, for someone in several, the way to ask the
 * same of another: the league chosen here is the one the pages open with, as in "Your league". */
import type { JSX } from "preact";

import type { AskPlace } from "./answer-parts";
import { chooseLeague, leagueOnLeaguePage, loadSetupWithLeague } from "./league-link";
import { namedLeague } from "./named-league";
import { setupKey } from "./setups";
import { switchEntries } from "./switch-entries";

export function AnswerLeague(props: {
  /** Left out where the answer is about no league. */
  readonly name: string | undefined;
  readonly place: AskPlace;
  readonly onSwitch: () => void;
}): JSX.Element {
  const { name } = props;
  const { store } = props.place;
  if (name === undefined) return <small />;
  const entries = switchEntries(store, loadSetupWithLeague(store)).filter(
    (entry) => entry.source.kind !== "typed",
  );
  if (entries.length < 2) return <small>{name}</small>;
  return (
    <select
      aria-label="League"
      value={setupKey(leagueOnLeaguePage(store))}
      onChange={(event) => {
        const entry = entries.find((one) => one.key === event.currentTarget.value);
        if (entry === undefined) return;
        chooseLeague(store, entry.source);
        props.onSwitch();
      }}
    >
      {entries.map((entry) => (
        <option key={entry.key} value={entry.key}>
          {namedLeague(entry.source, store)}
        </option>
      ))}
    </select>
  );
}
