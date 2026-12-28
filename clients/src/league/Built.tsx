/**
 * How teams were built (issue #2206): the share of each team's starting points that came
 * from its draft, its pickups and its trades, with yours large, week by week and player by
 * player.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { BuiltOut, BuiltViewOut, TeamBuiltOut } from "../core/api.gen";
import { TapName } from "../player/Tap";
import { Empty } from "../site/Empty";
import { Problem } from "../site/Problem";
import { BeforeWeekOne } from "./BeforeWeekOne";
import { loadBuilt, type LoadedBuilt } from "./built-load";
import {
  finding,
  LABEL,
  mixWords,
  shares,
  SOURCES,
  teamName,
  viewOf,
  type Source,
} from "./built-words";
import { BUILT_CSS } from "./built.styles";
import { usernameFor } from "./load";
import { Loading } from "./Loading";
import { MORE } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { Stale } from "./Stale";
import type { LeagueTab, TabProps } from "./types";

function useBuilt(props: TabProps, leagueId: string) {
  const { serverUrl, fetch, token, platform, storage } = props;
  const [loaded, setLoaded] = useState<LoadedBuilt | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    const username = usernameFor(storage, leagueId);
    void loadBuilt(fetch, serverUrl, token, platform, leagueId, username).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  return { loaded, retry: () => setAttempt((n) => n + 1) };
}

function League(props: TabProps & { readonly leagueId: string }): JSX.Element {
  const { loaded, retry } = useBuilt(props, props.leagueId);
  if (loaded === null) return <Loading shape="rows">Adding up every lineup…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") {
    return loaded.waiting === true ? (
      <BeforeWeekOne page="built" message={loaded.message} />
    ) : (
      <Stale message={loaded.message} />
    );
  }
  if (loaded.kind !== "ok") {
    return <Problem page what="how teams were built" message={loaded.message} onRetry={retry} />;
  }
  return <BuiltView built={loaded.built} />;
}

export function BuiltView({ built }: { readonly built: BuiltOut }): JSX.Element {
  const [skill, setSkill] = useState(false);
  const mine = built.teams.find((t) => t.team === built.myTeam);
  return (
    <div class="otl-page otlb" data-cols="">
      <section class="ots-card otl-leadcard otlb-wide" aria-labelledby="otlb-title">
        <h2 id="otlb-title" data-page-heading>
          Where the points came from
        </h2>
        <p class="otlb-finding">{finding(built)}</p>
        {mine !== undefined && (
          <div class="otlb-big">
            <Bar view={viewOf(mine, skill)} />
          </div>
        )}
        <div class="otlb-controls">
          <label>
            <input type="checkbox" checked={skill} onChange={() => setSkill(!skill)} />
            Without kickers and defenses
          </label>
        </div>
        <Key built={built} skill={skill} />
        <p class="otl-note">{note(built)}</p>
      </section>
      <Teams built={built} skill={skill} />
      {mine !== undefined && <Weeks view={viewOf(mine, skill)} />}
      {mine !== undefined && <Players view={viewOf(mine, skill)} />}
    </div>
  );
}

function note(built: BuiltOut): string {
  const said = "Points scored in the starting lineup, regular season weeks only.";
  return built.missingWeeks.length === 0
    ? said
    : `${said} Nothing for week ${built.missingWeeks.join(", ")}.`;
}

function Bar({ view }: { readonly view: BuiltViewOut }): JSX.Element {
  const list = shares(view.points);
  return (
    <>
      <div class="otlb-bar" aria-hidden="true">
        {list.map(({ source, percent }) => (
          <i key={source} data-source={source} style={{ width: `${percent}%` }} />
        ))}
      </div>
      <p class="otlb-mix">{mixWords(list)}</p>
    </>
  );
}

/** The sources anyone in the league has points from. */
function present(built: BuiltOut, skill: boolean): readonly Source[] {
  return SOURCES.filter((source) =>
    built.teams.some((team) => (viewOf(team, skill).points[source] ?? 0) > 0),
  );
}

function Key(props: { readonly built: BuiltOut; readonly skill: boolean }): JSX.Element {
  return (
    <ul class="otlb-key" aria-label="Colors">
      {present(props.built, props.skill).map((source) => (
        <li key={source}>
          <span class="otlb-dot" data-source={source} aria-hidden="true" />
          {LABEL[source]}
        </li>
      ))}
    </ul>
  );
}

function Teams(props: { readonly built: BuiltOut; readonly skill: boolean }): JSX.Element {
  const { built, skill } = props;
  const [by, setBy] = useState<Source>("drafted");
  const sources = present(built, skill);
  const of = (team: TeamBuiltOut): number => viewOf(team, skill).points[by] ?? 0;
  const sorted = [...built.teams].sort((a, b) => of(b) - of(a) || a.team - b.team);
  return (
    <section class="ots-card otlb-wide" aria-labelledby="otlb-all">
      <h2 id="otlb-all">Every team</h2>
      <div class="otlb-controls">
        <label>
          Most points from
          <select value={by} onChange={(e) => setBy(e.currentTarget.value as Source)}>
            {sources.map((source) => (
              <option key={source} value={source}>
                {LABEL[source]}
              </option>
            ))}
          </select>
        </label>
      </div>
      <ol class="otlb-teams">
        {sorted.map((team) => (
          <li key={team.team} data-mine={team.team === built.myTeam ? "" : undefined}>
            <p class="otlb-name">
              {teamName(built, team.team)}: {Math.round(of(team))} points
            </p>
            <Bar view={viewOf(team, skill)} />
          </li>
        ))}
      </ol>
    </section>
  );
}

function Weeks({ view }: { readonly view: BuiltViewOut }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otlb-weeks">
      <h2 id="otlb-weeks">Your weeks</h2>
      <ol class="otlb-weeks">
        {view.byWeek.map(({ week, points }) => (
          <li key={week}>
            <p class="otlb-name">Week {week}</p>
            <Bar view={{ ...view, points }} />
          </li>
        ))}
      </ol>
    </section>
  );
}

function Players({ view }: { readonly view: BuiltViewOut }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otlb-players">
      <h2 id="otlb-players">Your players</h2>
      {shares(view.points).map(({ source }) => (
        <div key={source}>
          <h3 class="otl-group">{LABEL[source]}</h3>
          <ul class="otlb-players">
            {(view.best[source] ?? []).map((player) => (
              <li key={player.playerId} class="ot-taps">
                <span>
                  <TapName player={player} />
                </span>
                <b>{player.points.toFixed(1)}</b>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

function BuiltPanel(props: TabProps): JSX.Element {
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
  if (props.platform === "yahoo") {
    return (
      <Empty heading="Sleeper and ESPN leagues only" headingId="otlb-yahoo">
        Yahoo's moves aren't read for this page.
      </Empty>
    );
  }
  return <League {...props} leagueId={leagueId} />;
}

export const builtTab: LeagueTab = {
  ...MORE.built,
  panel: (props) => <BuiltPanel {...props} />,
  css: BUILT_CSS,
};
