/** Depth chart watch, under the heading: the reading, the filters and the list. The old
 * page and Player news' Depth charts view both draw it. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { bareId } from "../core/player-id";
import type { TagsFetch } from "../core/tags";
import type { KeepersFetch, Loaded } from "../keepers/ask";
import { Loading } from "../league/Loading";
import { Problem } from "../site/Problem";
import { PlayerCell } from "../ui/PlayerPic";
import { DAYS, askDepth, askList, type DepthChangeOut, type DepthChangesOut } from "./load";
import { DEPTH_CSS } from "./styles";
import { dayWords, placeWords, wayOf } from "./words";

export interface DepthViewProps {
  readonly serverUrl: string;
  readonly fetch: KeepersFetch & TagsFetch;
  readonly token: string;
  /** The server wants a key: the page asks for a sign-in. */
  readonly onNeedsKey: () => void;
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

function useDepth(props: DepthViewProps) {
  const { fetch, serverUrl, token, days = DAYS } = props;
  const [result, setResult] = useState<Loaded<DepthChangesOut> | null>(null);
  const [mine, setMine] = useState<Mine>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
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
  }, [fetch, serverUrl, token, days, attempt]);
  return { result, mine, retry: (): void => setAttempt((n) => n + 1) };
}

export function DepthView(props: DepthViewProps): JSX.Element {
  const { onNeedsKey } = props;
  const { result, mine, retry } = useDepth(props);
  useEffect(() => {
    if (result?.kind === "needs-key") onNeedsKey();
  }, [result]);
  return (
    <>
      <style>{DEPTH_CSS}</style>
      {result === null && <Loading shape="rows">Reading the list…</Loading>}
      {result?.kind === "problem" && (
        <Problem page what="the list of changes" message={result.message} onRetry={retry} />
      )}
      {result?.kind === "ok" && (
        <List out={result.value} mine={mine} club={props.club ?? ""} days={props.days ?? DAYS} />
      )}
    </>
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
          From Sleeper&apos;s depth charts, checked once a day, so they can lag behind the club. A
          change shows once two days agree. These are the last {props.days} days.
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
    <li>
      <PlayerCell source="sleeper" player={{ ...change, team: change.club }} />
      <p class="ot-dw-move">
        <span>{placeWords(change)}</span>
        {way !== null && (
          <span class="ot-dw-way" data-way={way}>
            <span aria-hidden="true">{ARROWS[way][0]}</span> {ARROWS[way][1]}
          </span>
        )}
        {change.wasClub !== null && <a href="/app/today/?view=moves">Who went where</a>}
      </p>
    </li>
  );
}
