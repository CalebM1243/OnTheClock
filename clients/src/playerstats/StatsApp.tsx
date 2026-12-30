/**
 * Player stats (issue #2879): every player's numbers for any season since 1999, and any
 * weeks of this one. The server answers one question; sorting, searching and "At least"
 * are done here. The address holds the choices.
 */
import type { JSX } from "preact";
import type { FunctionComponent } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import type { PlayerStatsOut, StatRowOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Loading } from "../league/Loading";
import type { LeagueFetch } from "../league/load";
import { PlayerOpener } from "../player/Tap";
import { loadWhose, type Whose } from "../rankings/whose";
import { Empty } from "../site/Empty";
import { KeyForm } from "../site/KeyForm";
import { loadSetup } from "../site/league-setup";
import { FindPlayer } from "../site/FindPlayer";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { wasSignedIn } from "../site/signed-in-note";
import { PicturesFrom } from "../ui/pics";
import { SiteFooter } from "../ui/SiteNav";
import { queryOf, viewOf, type View } from "./address";
import type { ChartProps } from "./Chart";
import { csvOf, filtered, sorted, type Key } from "./columns";
import { Chips, Narrow, Pickers, type Change } from "./Controls";
import { loadStats, statsPath, type Loaded, type Question } from "./load";
import { SaveStats } from "./SaveStats";
import { StatsTable } from "./Table";

export interface StatsAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  /** The address's query, which may name what to show. */
  readonly search?: string;
}

/** The question a view asks. "Last 4" needs to know which week is the latest. */
export function questionOf(view: View, storage: TextStore, latest: number | null): Question {
  const { scoring, tePremium } = loadSetup(storage);
  const bonus = tePremium >= 0.75 ? "1" : tePremium >= 0.25 ? "0.5" : "0";
  const last = view.last4 && latest !== null ? Math.max(1, latest - 3) : null;
  return {
    season: view.season,
    from: view.last4 ? last : view.from,
    to: view.last4 ? null : view.to,
    position: view.position,
    per: view.per,
    scoring: view.scoring ?? scoring,
    tePremium: bonus,
  };
}

export function StatsApp(props: StatsAppProps): JSX.Element {
  const { serverUrl, storage, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [view, setView] = useState(() => viewOf(props.search ?? ""));
  const [attempt, setAttempt] = useState(0);
  const { loaded, last, question } = useStats(props, token, view, attempt);
  const whose = useWhose(props, token);
  useAddress(queryOf(view));
  const onPick: Change = (change) => setView((was) => ({ ...was, player: null, ...change }));

  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setAttempt((n) => n + 1);
  };
  if (useSignedOut(token, loaded?.kind === "needs-key")) {
    const wrong = loaded?.kind === "needs-key" && loaded.wrongKey;
    return <SignInPage page="player-stats" wrongKey={wrong} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PlayerOpener
        platform="sleeper"
        serverUrl={serverUrl}
        storage={storage}
        fetch={fetch}
        token={token}
        chosen
      >
        <PicturesFrom platform="sleeper">
          <PageHeader
            page="player-stats"
            under={<FindPlayer />}
            heading="Player stats"
            line="Every player's numbers, for any season since 1999."
          />
          <div class="ots-page">
            {last !== null && (
              <Pickers view={view} scoring={question.scoring} stats={last} onPick={onPick} />
            )}
            <Body
              loaded={loaded}
              view={view}
              whose={whose}
              onPick={onPick}
              onKey={useKey}
              onRetry={() => setAttempt((n) => n + 1)}
              chart={{
                scoring: question.scoring,
                server: { fetch, serverUrl, token },
                before: () => lastSeason(props, token, question, last?.season),
              }}
            />
          </div>
          <SiteFooter />
        </PicturesFrom>
      </PlayerOpener>
    </div>
  );
}

/** The same question a season earlier, whole season; `null` when it can't be read. */
async function lastSeason(
  props: StatsAppProps,
  token: string,
  question: Question,
  season: number | undefined,
): Promise<readonly StatRowOut[] | null> {
  if (season === undefined) return null;
  const asked = { ...question, season: season - 1, from: null, to: null };
  const got = await loadStats(props.fetch, props.serverUrl, token, asked);
  return got.kind === "ok" ? got.stats.players : null;
}

type ChartExtra = Pick<ChartProps, "scoring" | "server" | "before">;

/** The chart's script, fetched the first time the chart is asked for. */
function useChart(wanted: boolean): FunctionComponent<ChartProps> | null {
  const [Chart, setChart] = useState<FunctionComponent<ChartProps> | null>(null);
  useEffect(() => {
    if (wanted) void import("./Chart").then((m) => setChart(() => m.StatsChart));
  }, [wanted]);
  return Chart;
}

const SHOWS = [
  ["table", "Table"],
  ["chart", "Chart"],
] as const;

/** The answer on screen, and the last good one, which keeps the choices drawn. */
function useStats(
  props: StatsAppProps,
  token: string,
  view: View,
  attempt: number,
): {
  readonly loaded: Loaded | null;
  readonly last: PlayerStatsOut | null;
  readonly question: Question;
} {
  const { serverUrl, storage, fetch } = props;
  const [got, setGot] = useState<{ path: string; loaded: Loaded } | null>(null);
  const [last, setLast] = useState<PlayerStatsOut | null>(null);
  const latest = last?.source === "weeks" ? last.latestWeek : null;
  const question = questionOf(view, storage, latest);
  const path = statsPath(question);
  useEffect(() => {
    let live = true;
    void loadStats(fetch, serverUrl, token, question).then((loaded) => {
      if (!live) return;
      setGot({ path, loaded });
      if (loaded.kind === "ok") setLast(loaded.stats);
    });
    return () => {
      live = false;
    };
    // `path` says all of `question`.
  }, [fetch, serverUrl, token, path, attempt]);
  useEffect(() => setGot(null), [attempt]);
  return { loaded: got?.path === path ? got.loaded : null, last, question };
}

/** Who has whom: `undefined` while it is being read, `null` when nobody can be marked. */
function useWhose(props: StatsAppProps, token: string): Whose | null | undefined {
  const { serverUrl, storage, fetch } = props;
  const [whose, setWhose] = useState<Whose | null | undefined>(undefined);
  useEffect(() => {
    if (token === "" && !wasSignedIn(storage)) {
      setWhose(null);
      return;
    }
    let live = true;
    void loadWhose(storage, fetch, serverUrl, token).then((found) => {
      if (live) setWhose(() => found);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, storage, token]);
  return whose;
}

/** Keep the choice in the address, adding nothing to the history. */
function useAddress(search: string): void {
  useEffect(() => {
    if (location.search === search) return;
    history.replaceState(history.state, "", `${location.pathname}${search}`);
  }, [search]);
}

function Body(props: {
  readonly loaded: Loaded | null;
  readonly view: View;
  readonly whose: Whose | null | undefined;
  readonly onPick: Change;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
  readonly chart: ChartExtra;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading shape="rows">Adding up the numbers…</Loading>;
  if (loaded.kind === "needs-key") {
    return <KeyForm wrongKey={loaded.wrongKey} onKey={props.onKey} />;
  }
  if (loaded.kind === "problem") {
    return <Problem page what="stats" message={loaded.message} onRetry={props.onRetry} />;
  }
  const { stats } = loaded;
  if (stats.closed !== null) {
    return (
      <Empty heading="No stats now" action={{ label: "Try again", onClick: props.onRetry }}>
        {stats.closed}
      </Empty>
    );
  }
  return (
    <Listed
      stats={stats}
      view={props.view}
      whose={props.whose}
      onPick={props.onPick}
      chart={props.chart}
    />
  );
}

/** What the oldest years keep, and who an average leaves out. */
export function notes(stats: PlayerStatsOut): readonly string[] {
  return [
    stats.source === "best" ? "These years keep only about the best 60 at each position." : "",
    stats.hidden > 0 ? `${stats.hidden} who played under a third of the games are left out.` : "",
  ].filter(Boolean);
}

function Listed(props: {
  readonly stats: PlayerStatsOut;
  readonly view: View;
  readonly whose: Whose | null | undefined;
  readonly onPick: Change;
  readonly chart: ChartExtra;
}): JSX.Element {
  const { stats, view, whose, onPick } = props;
  // The oldest seasons number players their own way: a league can't be laid over them.
  const league = stats.source !== "best" && whose !== null && whose !== undefined;
  const who = stats.source === "best" || whose === null ? "all" : view.who;
  const theirs = useMemo(
    () =>
      who === "all" || !whose
        ? stats.players
        : stats.players.filter((row) => whose(row) === (who === "mine" ? "yours" : "free")),
    [stats, who, whose],
  );
  const rows = useMemo(
    () => sorted(filtered(theirs, view), view.sort, view.dir),
    [theirs, view.q, view.min, view.sort, view.dir],
  );
  const onSort = (key: Key): void => {
    if (key === view.sort) onPick({ dir: view.dir === "up" ? "down" : "up" });
    else onPick({ sort: key, dir: key === "name" ? "up" : "down", min: null });
  };
  if (who !== "all" && whose === undefined) {
    return <Loading shape="rows">Reading your league's teams…</Loading>;
  }
  return (
    <>
      <Chips
        label="Table or chart"
        options={SHOWS}
        value={view.chart ? "chart" : "table"}
        onPick={(show) => onPick({ chart: show === "chart" })}
      />
      <Narrow view={view} league={league} chart={view.chart} onPick={onPick} />
      {notes(stats).map((note) => (
        <p key={note} class="otps-note">
          {note}
        </p>
      ))}
      {view.chart ? (
        <Charted {...props} rows={theirs} />
      ) : (
        <Tabled {...props} rows={rows} onSort={onSort} />
      )}
    </>
  );
}

function Charted(
  props: Parameters<typeof Listed>[0] & { readonly rows: readonly StatRowOut[] },
): JSX.Element {
  const Chart = useChart(true);
  if (Chart === null) return <Loading shape="rows">Drawing the chart…</Loading>;
  return (
    <Chart
      {...props.chart}
      rows={props.rows}
      view={props.view}
      season={props.stats.season}
      whose={props.whose}
      onPick={props.onPick}
    />
  );
}

function Tabled(
  props: Parameters<typeof Listed>[0] & {
    readonly rows: readonly StatRowOut[];
    readonly onSort: (key: Key) => void;
  },
): JSX.Element {
  const { rows, stats, view, onPick, onSort } = props;
  const who = stats.source === "best" || props.whose === null ? "all" : view.who;
  if (rows.length === 0) {
    return (
      <Empty
        heading="Nobody matches"
        action={{ label: "Show everyone", onClick: () => onPick({ q: "", min: null, who: "all" }) }}
      >
        Try a shorter name or a lower number.
      </Empty>
    );
  }
  return (
    <>
      <StatsTable
        key={`${view.position} ${view.sort} ${view.dir} ${who}`}
        rows={rows}
        source={stats.source}
        position={view.position}
        sort={view.sort}
        dir={view.dir}
        at={view.player}
        onSort={onSort}
      />
      <SaveStats
        name={`handcuff-player-stats-${stats.season}.csv`}
        text={() => csvOf(rows, view.position)}
      />
    </>
  );
}
