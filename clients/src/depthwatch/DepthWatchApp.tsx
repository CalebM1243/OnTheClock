/** Depth chart watch (issue #2707): who moved up or down a club's chart, newest first. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { bareId } from "../core/player-id";
import type { TagsFetch } from "../core/tags";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { KeepersFetch, Loaded } from "../keepers/ask";
import { Loading } from "../league/Loading";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { PlayerCell } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";
import { teamWash } from "../ui/team-colors";
import { DAYS, askDepth, askList, type DepthChangeOut, type DepthChangesOut } from "./load";
import { dayWords, placeWords, wayOf } from "./words";

export interface DepthWatchProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: KeepersFetch & TagsFetch;
  /** The club a team page sent the reader here for, "" for all. */
  readonly club?: string;
  /** How far back to look: 30 from a team page's "Moved this month", else 60. */
  readonly days?: number;
}

interface Chosen {
  readonly position: string;
  readonly club: string;
  readonly mine: boolean;
}

type Mine = ReadonlySet<string> | null;

function useDepth(props: DepthWatchProps, token: string, waiting: boolean) {
  const { fetch, serverUrl, days = DAYS } = props;
  const [result, setResult] = useState<Loaded<DepthChangesOut> | null>(null);
  const [mine, setMine] = useState<Mine>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (waiting) return undefined;
    let live = true;
    setResult(null);
    void askDepth(fetch, serverUrl, token, days).then((got) => {
      if (live) setResult(got);
    });
    void askList(fetch, serverUrl, token).then((got) => {
      if (live) setMine(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, days, waiting, attempt]);
  return { result, mine, retry: (): void => setAttempt((n) => n + 1) };
}

export function DepthWatchApp(props: DepthWatchProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [locked, setLocked] = useState(false);
  const signedOut = useSignedOut(token, locked);
  const { result, mine, retry } = useDepth(props, token, signedOut);
  useEffect(() => {
    if (result?.kind === "needs-key") setLocked(true);
  }, [result]);
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setToken(key);
      setLocked(false);
    };
    return <SignInPage page="depth" wrongKey={locked && token !== ""} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader page={null} heading="Depth chart watch" line="Who moved up or down." />
      {result === null && <Loading shape="rows">Reading the list…</Loading>}
      {result?.kind === "problem" && (
        <Problem page what="the list of changes" message={result.message} onRetry={retry} />
      )}
      {result?.kind === "ok" && (
        <List out={result.value} mine={mine} club={props.club ?? ""} days={props.days ?? DAYS} />
      )}
      <SiteFooter from="depth-watch" />
    </div>
  );
}

const shows = (change: DepthChangeOut, chosen: Chosen, mine: Mine): boolean =>
  (chosen.position === "" || change.position === chosen.position) &&
  (chosen.club === "" || change.club === chosen.club || change.wasClub === chosen.club) &&
  (!chosen.mine || (mine?.has(bareId(change.playerId)) ?? false));

function nothingWords(out: DepthChangesOut, shown: number): string {
  if (out.since === null) return "We haven't looked at the list yet. Come back tomorrow.";
  if (out.changes.length === 0) return "Nobody has moved on a depth chart yet.";
  return shown === 0 ? "No changes match what you chose." : "";
}

function List(props: {
  readonly out: DepthChangesOut;
  readonly mine: Mine;
  readonly club: string;
  readonly days: number;
}): JSX.Element {
  const { out, mine } = props;
  const [chosen, setChosen] = useState<Chosen>({ position: "", club: props.club, mine: false });
  const shown = out.changes.filter((c) => shows(c, chosen, mine));
  const days = [...new Set(shown.map((c) => c.day))];
  const nothing = nothingWords(out, shown.length);
  return (
    <>
      <section class="ots-card">
        <p>
          This follows Sleeper&apos;s list of depth charts, compared once a day. The list can lag
          behind the club. A change shows once two days agree, dated to the first. These are the
          last {props.days} days.
          {out.since !== null && ` We have been watching since ${dayWords(out.since)}.`}
        </p>
        <Filters changes={out.changes} chosen={chosen} onChoose={setChosen} mine={mine} />
      </section>
      {nothing !== "" && (
        <p class="ots-card" role="status">
          {nothing}
        </p>
      )}
      {days.map((day) => (
        <section class="ots-card" key={day} aria-labelledby={`ot-dw-${day}`}>
          <h2 id={`ot-dw-${day}`}>{dayWords(day)}</h2>
          <ul class="ot-dw-list">
            {shown
              .filter((c) => c.day === day)
              .map((c) => (
                <Row key={`${c.playerId}-${c.after ?? "off"}`} change={c} />
              ))}
          </ul>
        </section>
      ))}
    </>
  );
}

function Pick(props: {
  readonly label: string;
  readonly value: string;
  readonly options: readonly string[];
  readonly onChoose: (value: string) => void;
}): JSX.Element {
  return (
    <label>
      {props.label}
      <select
        value={props.value}
        onChange={(e) => props.onChoose((e.target as HTMLSelectElement).value)}
      >
        <option value="">All</option>
        {props.options.map((o) => (
          <option key={o}>{o}</option>
        ))}
      </select>
    </label>
  );
}

function Filters(props: {
  readonly changes: readonly DepthChangeOut[];
  readonly chosen: Chosen;
  readonly onChoose: (chosen: Chosen) => void;
  readonly mine: Mine;
}): JSX.Element {
  const { chosen, onChoose } = props;
  const named = props.changes.flatMap((c) => [c.club, c.wasClub ?? c.club]);
  const clubs = [...new Set([...named, ...(chosen.club === "" ? [] : [chosen.club])])].sort();
  return (
    <div class="ot-dw-choices">
      <Pick
        label="Position"
        value={chosen.position}
        options={["QB", "RB", "WR", "TE"]}
        onChoose={(position) => onChoose({ ...chosen, position })}
      />
      <Pick
        label="Club"
        value={chosen.club}
        options={clubs}
        onChoose={(club) => onChoose({ ...chosen, club })}
      />
      {props.mine !== null && (
        <label class="ot-dw-mine">
          <input
            type="checkbox"
            checked={chosen.mine}
            onChange={(e) => onChoose({ ...chosen, mine: (e.target as HTMLInputElement).checked })}
          />
          Only my list
        </label>
      )}
    </div>
  );
}

const ARROWS = { up: ["↑", "Up"], down: ["↓", "Down"] } as const;

function Row({ change }: { readonly change: DepthChangeOut }): JSX.Element {
  const way = wayOf(change);
  return (
    <li style={{ "--team": teamWash(change.club) }}>
      <PlayerCell source="sleeper" player={{ ...change, team: change.club }} />
      <p class="ot-dw-move">
        <span>{placeWords(change)}</span>
        {way !== null && (
          <span class="ot-dw-way" data-way={way}>
            <span aria-hidden="true">{ARROWS[way][0]}</span> {ARROWS[way][1]}
          </span>
        )}
        {change.wasClub !== null && <a href="/app/moves/">Who went where</a>}
      </p>
    </li>
  );
}
