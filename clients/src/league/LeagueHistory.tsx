/**
 * League history (issue #1410): every champion, everyone's all-time record, and the best and
 * worst of it, from the same games as Rivalries. An ESPN league's champions are the ones
 * written down since ESPN decided a final the extension read (issue #2338).
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { ChampionOut, HistoryOut, RecordOut, RunOut } from "../core/api.gen";
import { Empty } from "../site/Empty";
import { Icon } from "../site/Icon";
import { Problem } from "../site/Problem";
import { BeforeWeekOne } from "./BeforeWeekOne";
import { loadHistory, type LoadedHistory } from "./history-load";
import { usernameFor, type Platform } from "./load";
import { Loading } from "./Loading";
import { useMoreLines } from "./more-facts";
import { meta } from "./more-meta";
import { seasonsLine } from "./more-lines";
import { NoLeague, useChosenLeague } from "./Moves";
import { markMine, teamLabel, type TeamNames } from "./names";
import { NeedsKey } from "./NeedsKey";
import { Stale } from "./Stale";
import { Figure, TeamRow } from "./TeamRow";
import type { LeagueTab, TabProps } from "./types";

function useHistory(props: TabProps, leagueId: string) {
  const { serverUrl, fetch, token, platform, storage } = props;
  const [loaded, setLoaded] = useState<LoadedHistory | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    const username = usernameFor(storage, leagueId);
    void loadHistory(fetch, serverUrl, token, platform, leagueId, username).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  return { loaded, retry: () => setAttempt((n) => n + 1) };
}

/** How many seasons the answer holds anything of. */
export function seasonsIn(data: HistoryOut): number {
  const years = [data.firstSeason, data.lastSeason, ...data.champions.map((c) => c.season)];
  return new Set(years.filter((year) => year !== null && year !== undefined)).size;
}

function LeagueHistory(props: TabProps & { readonly leagueId: string }): JSX.Element {
  const { loaded, retry } = useHistory(props, props.leagueId);
  // "Opens after week 1": nothing was played in it yet, in this season or an earlier one.
  const none = loaded?.kind === "stale" && loaded.waiting === true;
  const seasons = none ? 0 : loaded?.kind === "ok" ? seasonsIn(loaded.history) : undefined;
  useMoreLines(
    props.leagueId,
    seasons === undefined ? undefined : { history: seasonsLine(seasons) },
  );
  if (loaded === null) return <Loading>Reading your league's games…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") {
    return loaded.waiting === true ? (
      <BeforeWeekOne page="history" message={loaded.message} />
    ) : (
      <Stale message={loaded.message} />
    );
  }
  if (loaded.kind !== "ok") {
    return <Problem page what="the league history" message={loaded.message} onRetry={retry} />;
  }
  return <HistoryView data={loaded.history} platform={props.platform} />;
}

export function HistoryView(props: {
  readonly data: HistoryOut;
  readonly platform: Platform;
}): JSX.Element {
  const { data, platform } = props;
  if (seasonsIn(data) < 2 && data.champions.length === 0) {
    return (
      <Empty heading="This page needs a second season.">
        It will list champions and everyone's all-time record once there are two.
      </Empty>
    );
  }
  const names = markMine(data.teamNames, data.myTeam);
  return (
    <div class="otl-page otlh" data-cols="">
      <Champions data={data} names={names} platform={platform} />
      <AllTime data={data} names={names} />
      <Marks data={data} names={names} />
      {platform !== "yahoo" && (
        <a class="ot-btn" href="/app/career/">
          Your career
        </a>
      )}
    </div>
  );
}

interface PartProps {
  readonly data: HistoryOut;
  readonly names: TeamNames;
}

function Champions(props: PartProps & { readonly platform: Platform }): JSX.Element {
  const { data, names, platform } = props;
  return (
    <section class="ots-card otl-leadcard" aria-labelledby="otlh-champions">
      <h2 id="otlh-champions" data-page-heading>
        Champions
      </h2>
      {data.champions.length === 0 ? (
        <p class="otl-note">{noChampions(platform)}</p>
      ) : (
        <>
          <ol class="otl-teams">
            {data.champions.map((champion, i) => (
              <li key={champion.season} class="ot-taps">
                <ChampionRow champion={champion} data={data} names={names} cup={i === 0} />
              </li>
            ))}
          </ol>
          {platform === "espn" && <p class="otl-note">{knownSince(data.champions)}</p>}
        </>
      )}
    </section>
  );
}

const noChampions = (platform: Platform): string =>
  platform === "espn"
    ? "No champion yet. One is listed once ESPN has decided a final and you open your league there."
    : "No season of this league has finished yet.";

const knownSince = (champions: readonly ChampionOut[]): string =>
  `Known since ${Math.min(...champions.map((c) => c.season))}. Earlier winners aren't listed.`;

/** The team's name that season, marked as yours when it still goes by it. */
function championName(champion: ChampionOut, team: number, props: PartProps): string {
  const { name } = champion;
  const unchanged = !name || name === props.data.teamNames?.[String(team)];
  return unchanged ? teamLabel(props.names, team) : name;
}

/** The newest winner holds the cup. */
function ChampionRow(
  props: PartProps & { readonly champion: ChampionOut; readonly cup: boolean },
): JSX.Element {
  const { season, team, former } = props.champion;
  const year = <span class="otlh-year">{season}</span>;
  if (team === null || team === undefined) {
    return (
      <>
        {year} <span class="otl-team-words">{former ? "A former manager" : "Not known"}</span>
      </>
    );
  }
  return (
    <>
      {year}{" "}
      <TeamRow
        opens
        team={team}
        name={championName(props.champion, team, props)}
        right={props.cup ? <Icon name="trophy" size={28} /> : undefined}
      />
    </>
  );
}

/** "12-4", or "12-4-1" with ties. */
const tally = (r: RecordOut): string => `${r.wins}-${r.losses}${r.ties > 0 ? `-${r.ties}` : ""}`;

const counted = (data: HistoryOut): string =>
  data.firstSeason === data.lastSeason
    ? `Regular season ${data.firstSeason}, managers still in the league.`
    : `Regular seasons ${data.firstSeason} to ${data.lastSeason}, managers still in the league.`;

function AllTime({ data, names }: PartProps): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otlh-all">
      <h2 id="otlh-all">All-time</h2>
      <p class="otl-note">{counted(data)}</p>
      <ol class="otl-teams">
        {data.records.map((record, i) => (
          <li
            key={record.team}
            class="ot-taps"
            data-mine={record.team === data.myTeam ? "" : undefined}
          >
            <TeamRow
              opens
              team={record.team}
              name={teamLabel(names, record.team)}
              place={i + 1}
              right={<Figure>{tally(record)}</Figure>}
            >
              <span class="otl-team-sub">
                {record.seasons} {record.seasons === 1 ? "season" : "seasons"},{" "}
                {record.pointsPerGame.toFixed(1)} a game
              </span>
            </TeamRow>
          </li>
        ))}
      </ol>
    </section>
  );
}

const seasonSentence = (names: TeamNames, r: RecordOut): string =>
  `${teamLabel(names, r.team)} went ${tally(r)} in ${r.season}, ` +
  `scoring ${r.pointsPerGame.toFixed(1)} points a game.`;

const runSentence = (names: TeamNames, run: RunOut, what: string): string =>
  `${teamLabel(names, run.team)} ${what} ${run.games} in a row in ${run.season}.`;

/** The best season, the worst one and the longest runs, a sentence each. */
function Marks({ data, names }: PartProps): JSX.Element {
  const { best, worst, winningRun, losingRun } = data;
  const marks: readonly (readonly [string, string | null])[] = [
    ["Best season", best ? seasonSentence(names, best) : null],
    ["Worst season", worst ? seasonSentence(names, worst) : null],
    ["Longest winning run", winningRun ? runSentence(names, winningRun, "won") : null],
    ["Longest losing run", losingRun ? runSentence(names, losingRun, "lost") : null],
  ];
  return (
    <section class="ots-card" aria-labelledby="otlh-marks">
      <h2 id="otlh-marks">For the record</h2>
      <dl class="otlh-marks">
        {marks.map(([label, sentence]) =>
          sentence === null ? null : (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{sentence}</dd>
            </div>
          ),
        )}
      </dl>
    </section>
  );
}

function HistoryPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return (
      <NoLeague
        leagueId={leagueId}
        platform={props.platform}
        storage={props.storage}
        token={props.token}
      />
    );
  }
  return <LeagueHistory {...props} leagueId={leagueId} />;
}

export const historyTab: LeagueTab = {
  ...meta("history"),
  panel: (props) => <HistoryPanel {...props} />,
};
