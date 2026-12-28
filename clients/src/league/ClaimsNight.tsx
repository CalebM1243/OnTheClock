/**
 * The whole league's waiver results (issue #2203, Sleeper): the largest bid and the most
 * wanted player on top, then each run player by player, with who else tried and what each
 * team has left. A report only: no advice on bids.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { ClaimedOut, ClaimRunOut, ClaimsNightOut } from "../core/api.gen";
import { Tap, TapName } from "../player/Tap";
import { Empty } from "../site/Empty";
import { Problem } from "../site/Problem";
import { PlayerMeta } from "../ui/PlayerMeta";
import { BeforeWeekOne } from "./BeforeWeekOne";
import { highlights, otherText, runDay, teamName, wonText } from "./claims-words";
import { loadClaims, type LoadedClaims } from "./claims-load";
import { CLAIMS_CSS } from "./claims.styles";
import { usernameFor } from "./load";
import { Loading } from "./Loading";
import { MORE } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { Stale } from "./Stale";
import type { LeagueTab, TabProps } from "./types";

function useClaims(props: TabProps, leagueId: string, week: number | null) {
  const { serverUrl, fetch, token, storage } = props;
  const [loaded, setLoaded] = useState<LoadedClaims | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    const username = usernameFor(storage, leagueId);
    void loadClaims(fetch, serverUrl, token, leagueId, week, username).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, leagueId, week, attempt]);
  return { loaded, retry: () => setAttempt((n) => n + 1) };
}

function Night(props: TabProps & { readonly leagueId: string }): JSX.Element {
  const [week, setWeek] = useState<number | null>(null);
  const { loaded, retry } = useClaims(props, props.leagueId, week);
  if (loaded === null) return <Loading shape="rows">Reading the league's claims…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") {
    return loaded.waiting === true ? (
      <BeforeWeekOne page="claims" message={loaded.message} />
    ) : (
      <Stale message={loaded.message} />
    );
  }
  if (loaded.kind !== "ok") {
    return <Problem page what="the waiver results" message={loaded.message} onRetry={retry} />;
  }
  return <ClaimsView night={loaded.night} onWeek={setWeek} />;
}

export function ClaimsView(props: {
  readonly night: ClaimsNightOut;
  readonly onWeek: (week: number) => void;
}): JSX.Element {
  const { night, onWeek } = props;
  return (
    <div class="otl-page otcn" data-cols="">
      <Lead night={night} onWeek={onWeek} />
      {night.runs.map((run) => (
        <Run key={run.ranAt} night={night} run={run} />
      ))}
    </div>
  );
}

function Lead(props: {
  readonly night: ClaimsNightOut;
  readonly onWeek: (week: number) => void;
}): JSX.Element {
  const { night, onWeek } = props;
  const { week, currentWeek } = night;
  const top = highlights(night);
  return (
    <section class="ots-card otl-leadcard otcn-wide" aria-labelledby="otcn-title">
      <h2 id="otcn-title" data-page-heading>
        Week {week}
      </h2>
      {night.runs.length === 0 && <p>Nobody put in a claim in week {week}.</p>}
      {top.length > 0 && (
        <dl class="otcn-top">
          {top.map(({ title, claimed, words }) => (
            <div key={title}>
              <dt>{title}</dt>
              <dd>
                <strong>
                  <TapName player={claimed.player} />
                </strong>
                . {words}
              </dd>
            </div>
          ))}
        </dl>
      )}
      <div class="otcn-weeks">
        {week > 1 && (
          <button type="button" class="ot-btn" onClick={() => onWeek(week - 1)}>
            Week {week - 1}
          </button>
        )}
        {week < currentWeek && (
          <button type="button" class="ot-btn" onClick={() => onWeek(week + 1)}>
            Week {week + 1}
          </button>
        )}
      </div>
    </section>
  );
}

function Run(props: { readonly night: ClaimsNightOut; readonly run: ClaimRunOut }): JSX.Element {
  const { night, run } = props;
  const id = `otcn-${Date.parse(run.ranAt)}`;
  return (
    <section class="ots-card otcn-wide" aria-labelledby={id}>
      <h2 id={id}>{runDay(run.ranAt)}</h2>
      <ul class="otl-over-list">
        {run.players.map((claimed) => (
          <Player key={claimed.player.playerId} night={night} claimed={claimed} />
        ))}
      </ul>
      {run.money.length > 0 && <Money night={night} run={run} />}
    </section>
  );
}

function Player(props: {
  readonly night: ClaimsNightOut;
  readonly claimed: ClaimedOut;
}): JSX.Element {
  const { night, claimed } = props;
  return (
    <li class="otl-over-row ot-taps">
      <span class="otl-avatar">
        <Tap player={claimed.player} />
      </span>
      <span class="otl-over-words">
        <strong>
          <TapName player={claimed.player} />
        </strong>
        <PlayerMeta player={claimed.player} />
        <span>{wonText(night, claimed)}</span>
        {claimed.dropped !== null && (
          <span class="otl-note">
            Dropped <TapName player={claimed.dropped} />
          </span>
        )}
        {claimed.others.length > 0 && (
          <ul class="otcn-others" aria-label={`Who else claimed ${claimed.player.name}`}>
            {claimed.others.map((other) => (
              <li key={other.team}>{otherText(night, other)}</li>
            ))}
          </ul>
        )}
        {claimed.wouldHaveWon !== null && (
          <span class="otcn-near">You would have won with ${claimed.wouldHaveWon}.</span>
        )}
      </span>
    </li>
  );
}

function Money(props: { readonly night: ClaimsNightOut; readonly run: ClaimRunOut }): JSX.Element {
  const { night, run } = props;
  return (
    <details class="otcn-money">
      <summary>Money left after this run</summary>
      <ul class="otcn-money">
        {run.money.map(({ team, left }) => (
          <li key={team} data-mine={team === night.myTeam ? "" : undefined}>
            <span>{teamName(night, team)}</span>
            <b>${left}</b>
          </li>
        ))}
      </ul>
    </details>
  );
}

function ClaimsPanel(props: TabProps): JSX.Element {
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
  if (props.platform !== "sleeper") {
    return (
      <Empty heading="Sleeper leagues only" headingId="otcn-sleeper">
        ESPN and Yahoo don't send other teams' claims.
      </Empty>
    );
  }
  return <Night {...props} leagueId={leagueId} />;
}

export const claimsTab: LeagueTab = {
  ...MORE.claims,
  panel: (props) => <ClaimsPanel {...props} />,
  css: CLAIMS_CSS,
};
