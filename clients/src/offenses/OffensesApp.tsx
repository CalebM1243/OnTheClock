/** The page on how each offense plays (`/app/offenses/`). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { FiguresOut, OffenseOut, OffensesOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { Loading } from "../league/Loading";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { Chart } from "./Chart";
import * as words from "./figures";
import { loadOffenses, type LoadedOffenses } from "./load";

export interface OffensesAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

export function OffensesApp(props: OffensesAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [loaded, setLoaded] = useState<LoadedOffenses | null>(null);
  const [attempt, setAttempt] = useState(0);
  const signedOut = useSignedOut(token, loaded?.kind === "needs-key");
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadOffenses(props.fetch, props.serverUrl, token).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [token, attempt]);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  if (signedOut) {
    const wrongKey = loaded?.kind === "needs-key" && loaded.wrongKey;
    return <SignInPage page="offenses" wrongKey={wrongKey} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader page={null} title={words.HEADING} line={words.LINE} />
      <div class="ots-page otof">
        <Body loaded={loaded} onRetry={() => setAttempt((n) => n + 1)} />
      </div>
      <SiteFooter current="/app/offenses/" />
    </div>
  );
}

function Body(props: {
  readonly loaded: LoadedOffenses | null;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading>Reading this season's plays…</Loading>;
  if (loaded.kind !== "ok") {
    const message = "message" in loaded ? loaded.message : "Sign in again.";
    return <Problem page what="the offenses" message={message} onRetry={props.onRetry} />;
  }
  if (loaded.found.season === null) return <p class="ots-card otof-note">{words.NOT_YET}</p>;
  return <Offenses found={loaded.found} />;
}

function Offenses(props: { readonly found: OffensesOut }): JSX.Element {
  const { found } = props;
  const [recent, setRecent] = useState(false);
  const [chosen, setChosen] = useState<string | null>(null);
  const team = found.teams.find((one) => one.team === chosen) ?? null;
  return (
    <>
      <p class="otof-note">
        {found.season} through week {found.through}. {words.CLOSE}
      </p>
      <div class="ot-chips" role="group" aria-label="Games">
        <button type="button" aria-pressed={!recent} onClick={() => setRecent(false)}>
          Season
        </button>
        <button type="button" aria-pressed={recent} onClick={() => setRecent(true)}>
          Last 4 games
        </button>
      </div>
      {recent && <p class="otof-note">{words.FEW}</p>}
      <section class="ots-card otof-card" aria-label="Chart">
        <Chart teams={found.teams} recent={recent} chosen={chosen} onChoose={setChosen} />
      </section>
      {team !== null && <Card team={team} lastSeason={found.lastSeason} />}
      <Table found={found} recent={recent} onChoose={setChosen} />
      <p class="otof-note">{words.CREDIT}</p>
    </>
  );
}

function Card(props: {
  readonly team: OffenseOut;
  readonly lastSeason: number | null;
}): JSX.Element {
  const { team, lastSeason } = props;
  return (
    <section class="ots-card otof-card" aria-labelledby="otof-team" aria-live="polite">
      <h2 id="otof-team">{team.team}</h2>
      {team.sentence !== null && <p>{team.sentence}</p>}
      <dl class="otof-list">
        {words.COLUMNS.map((column) => (
          <div key={column.key}>
            <dt>{column.long}</dt>
            <dd>
              {words.shown(team.season[column.key], column)}
              <span class="otof-was">
                {`Last 4: ${words.shown(team.recent[column.key], column)}`}
                {team.lastSeason === null
                  ? ""
                  : ` · ${lastSeason}: ${words.shown(team.lastSeason[column.key], column)}`}
              </span>
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

interface Order {
  readonly key: words.Key | null;
  readonly down: boolean;
}

/** By team letters, or by one column, most first until pressed again. */
export function sorted(
  teams: readonly OffenseOut[],
  recent: boolean,
  order: Order,
): readonly OffenseOut[] {
  const { key, down } = order;
  if (key === null) return teams;
  const of = (one: OffenseOut): number | null => (recent ? one.recent : one.season)[key];
  return [...teams].sort((a, b) => {
    const [x, y] = [of(a), of(b)];
    if (x === null || y === null) return Number(x === null) - Number(y === null);
    return (down ? y - x : x - y) || a.team.localeCompare(b.team);
  });
}

function Table(props: {
  readonly found: OffensesOut;
  readonly recent: boolean;
  readonly onChoose: (team: string) => void;
}): JSX.Element {
  const { found, recent } = props;
  const [order, setOrder] = useState<Order>({ key: null, down: true });
  const sortBy = (key: words.Key): void =>
    setOrder({ key, down: order.key === key ? !order.down : true });
  const before = !recent && found.lastSeason !== null;
  return (
    <section class="ots-card otof-card" aria-labelledby="otof-all">
      <h2 id="otof-all">All teams</h2>
      {before && <p class="otof-was">The small number is {found.lastSeason}.</p>}
      <table class="otof-table" tabIndex={0} aria-labelledby="otof-all">
        <thead>
          <tr>
            <th scope="col">Team</th>
            {words.COLUMNS.map((column) => (
              <th
                key={column.key}
                scope="col"
                aria-sort={
                  order.key === column.key ? (order.down ? "descending" : "ascending") : "none"
                }
              >
                <button type="button" title={column.long} onClick={() => sortBy(column.key)}>
                  {column.short}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted(found.teams, recent, order).map((one) => (
            <Line
              key={one.team}
              team={one}
              figures={recent ? one.recent : one.season}
              before={before ? one.lastSeason : null}
              onChoose={props.onChoose}
            />
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Line(props: {
  readonly team: OffenseOut;
  readonly figures: FiguresOut;
  readonly before: FiguresOut | null;
  readonly onChoose: (team: string) => void;
}): JSX.Element {
  const { team, figures, before } = props;
  return (
    <tr>
      <th scope="row">
        <button type="button" onClick={() => props.onChoose(team.team)}>
          {team.team}
        </button>
      </th>
      {words.COLUMNS.map((column) => (
        <td key={column.key}>
          {words.shown(figures[column.key], column)}
          {before !== null && (
            <span class="otof-was">{words.shown(before[column.key], column)}</span>
          )}
        </td>
      ))}
    </tr>
  );
}
