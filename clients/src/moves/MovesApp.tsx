/** Who went where (issue #2209): what Sleeper's list has moved, newest first. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { KeepersFetch, Loaded } from "../keepers/ask";
import { Loading } from "../league/Loading";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { markOf, useMarks, type Marks } from "../touchdowns/mine";
import { PlayerCell } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";
import { teamWash } from "../ui/team-colors";
import { askMoves, type ClubChangeOut, type ClubChangesOut } from "./load";
import { dayWords, moveWords, numberWords, openWords } from "./words";

export interface MovesAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: KeepersFetch;
}

interface Chosen {
  readonly position: string;
  readonly club: string;
  readonly mine: boolean;
}

const EVERY: Chosen = { position: "", club: "", mine: false };

function useMoves(props: MovesAppProps, token: string, waiting: boolean) {
  const { fetch, serverUrl } = props;
  const [result, setResult] = useState<Loaded<ClubChangesOut> | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (waiting) return undefined;
    let live = true;
    setResult(null);
    void askMoves(fetch, serverUrl, token).then((got) => {
      if (live) setResult(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, waiting, attempt]);
  return { result, retry: (): void => setAttempt((n) => n + 1) };
}

export function MovesApp(props: MovesAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [locked, setLocked] = useState(false);
  const signedOut = useSignedOut(token, locked);
  const { result, retry } = useMoves(props, token, signedOut);
  const ids = result?.kind === "ok" ? result.value.changes.map((c) => c.playerId) : [];
  const marks = useMarks(props.fetch, props.serverUrl, token, storage, ids);
  useEffect(() => {
    if (result?.kind === "needs-key") setLocked(true);
  }, [result]);
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setToken(key);
      setLocked(false);
    };
    return <SignInPage page="moves" wrongKey={locked && token !== ""} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader page={null} heading="Who went where" line="Since we started looking." />
      {result === null && <Loading shape="rows">Reading the list…</Loading>}
      {result?.kind === "problem" && (
        <Problem page what="the list of moves" message={result.message} onRetry={retry} />
      )}
      {result?.kind === "ok" && <List out={result.value} marks={marks} />}
      <SiteFooter from="moves" />
    </div>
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
