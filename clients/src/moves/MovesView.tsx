/** Who went where, under the heading: the reading, the filters and the list. The old page
 * and Player news' Moves view both draw it. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import type { KeepersFetch } from "../keepers/ask";
import { Loading } from "../league/Loading";
import { Problem } from "../site/Problem";
import { KeptLine, useLast } from "../site/use-kept";
import { markOf, useMarks, type Marks } from "../touchdowns/mine";
import { PlayerCell } from "../ui/PlayerPic";
import { teamWash } from "../ui/team-colors";
import { askMoves, type ClubChangeOut, type ClubChangesOut } from "./load";
import { MOVES_CSS } from "./styles";
import { dayWords, moveWords, numberWords, openWords } from "./words";

export interface MovesViewProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: KeepersFetch;
  readonly token: string;
  /** The server wants a key: the page asks for a sign-in. */
  readonly onNeedsKey: () => void;
}

interface Chosen {
  readonly position: string;
  readonly club: string;
  readonly mine: boolean;
}

const EVERY: Chosen = { position: "", club: "", mine: false };

function useMoves(props: MovesViewProps) {
  const { fetch, serverUrl, storage, token } = props;
  const [attempt, setAttempt] = useState(0);
  const { loaded, kept } = useLast({
    storage,
    token,
    what: "moves",
    waiting: false,
    read: () => askMoves(fetch, serverUrl, token),
    again: [fetch, serverUrl, attempt],
  });
  return { result: loaded, kept, retry: (): void => setAttempt((n) => n + 1) };
}

export function MovesView(props: MovesViewProps): JSX.Element {
  const { storage, token, onNeedsKey } = props;
  const { result, kept, retry } = useMoves(props);
  const ids = result?.kind === "ok" ? result.value.changes.map((c) => c.playerId) : [];
  const marks = useMarks(props.fetch, props.serverUrl, token, storage, ids);
  useEffect(() => {
    if (result?.kind === "needs-key") onNeedsKey();
  }, [result]);
  return (
    <>
      <style>{MOVES_CSS}</style>
      {result === null && <Loading shape="rows">Reading the list…</Loading>}
      {result?.kind === "problem" && (
        <Problem page what="the list of moves" message={result.message} onRetry={retry} />
      )}
      <KeptLine shown={kept} what="the list of moves" onRetry={retry} />
      {result?.kind === "ok" && <List out={result.value} marks={marks} />}
    </>
  );
}

const shows = (change: ClubChangeOut, chosen: Chosen, marks: Marks | null): boolean =>
  (chosen.position === "" || change.position === chosen.position) &&
  (chosen.club === "" || change.before === chosen.club || change.after === chosen.club) &&
  (!chosen.mine || markOf(marks, change.playerId) === "Yours");

function List(props: { readonly out: ClubChangesOut; readonly marks: Marks | null }): JSX.Element {
  const { out, marks } = props;
  const [chosen, setChosen] = useState(EVERY);
  const shown = out.changes.filter((c) => shows(c, chosen, marks));
  const days = [...new Set(shown.map((c) => c.day))];
  const open = chosen.club === "" ? "" : openWords(chosen.club, out.changes);
  return (
    <>
      <section class="ots-card">
        <p>
          What Sleeper&apos;s list of players says, compared once a day. A move shows the day we
          first saw it, not the day it was signed. No forecast of who gets the work left behind.
        </p>
        <Filters changes={out.changes} chosen={chosen} onChoose={setChosen} marks={marks} />
      </section>
      <p class="otl-note" role="status">
        {shown.length === 1 ? "1 move." : `${shown.length} moves.`}
        {open !== "" && ` ${open}`}
      </p>
      {out.changes.length === 0 && (
        <p class="ots-card">
          {out.since === null
            ? "We haven't looked at the list yet. Come back tomorrow."
            : "Nobody has changed clubs since we started looking."}
        </p>
      )}
      {days.map((day) => (
        <section class="ots-card" key={day} aria-labelledby={`ot-mv-${day}`}>
          <h2 id={`ot-mv-${day}`}>{dayWords(day)}</h2>
          <ul class="ot-mv-list">
            {shown
              .filter((c) => c.day === day)
              .map((c) => (
                <Row key={`${c.playerId}-${c.after}`} change={c} out={out} marks={marks} />
              ))}
          </ul>
        </section>
      ))}
    </>
  );
}

function Filters(props: {
  readonly changes: readonly ClubChangeOut[];
  readonly chosen: Chosen;
  readonly onChoose: (chosen: Chosen) => void;
  readonly marks: Marks | null;
}): JSX.Element {
  const { chosen } = props;
  const clubs = [
    ...new Set(props.changes.flatMap((c) => [c.before, c.after]).filter((c) => c !== null)),
  ].sort();
  return (
    <div class="ot-mv-choices">
      <label>
        Position
        <select
          value={chosen.position}
          onChange={(e) =>
            props.onChoose({ ...chosen, position: (e.target as HTMLSelectElement).value })
          }
        >
          <option value="">All</option>
          {["QB", "RB", "WR", "TE", "K"].map((p) => (
            <option key={p}>{p}</option>
          ))}
        </select>
      </label>
      <label>
        Club
        <select
          value={chosen.club}
          onChange={(e) =>
            props.onChoose({ ...chosen, club: (e.target as HTMLSelectElement).value })
          }
        >
          <option value="">All</option>
          {clubs.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
      </label>
      {props.marks !== null && (
        <label class="ot-mv-mine">
          <input
            type="checkbox"
            checked={chosen.mine}
            onChange={(e) =>
              props.onChoose({ ...chosen, mine: (e.target as HTMLInputElement).checked })
            }
          />
          Your players only
        </label>
      )}
    </div>
  );
}

function Row(props: {
  readonly change: ClubChangeOut;
  readonly out: ClubChangesOut;
  readonly marks: Marks | null;
}): JSX.Element {
  const { change } = props;
  const team = change.after ?? change.before;
  const mark = markOf(props.marks, change.playerId);
  const numbers = numberWords(change, props.out.season);
  return (
    <li style={{ "--team": teamWash(team) }}>
      <PlayerCell source="sleeper" player={{ ...change, team }}>
        {mark !== null && <span class="ot-mv-mark">{mark}</span>}
      </PlayerCell>
      <p>{moveWords(change)}</p>
      {numbers !== "" && <p class="ot-mv-numbers">{numbers}</p>}
    </li>
  );
}
