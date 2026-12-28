/**
 * Sunday on the TV (#2150): every matchup of the league, live, from the same answer the
 * Lineup tab reads. Nothing of the person's is drawn: no advice, no swaps, no claims, and
 * no mark on their own team, except in a phone's list (#2579).
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AroundOut } from "../core/api.gen";
import { sinceText } from "../core/clock";
import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { asOfWords } from "../league/AroundLeague";
import { BEFORE_WEEK_ONE, ESPN_404, loadPlatform, type LeagueFetch } from "../league/load";
import { NoEspnLeague, UNREAD_HEADING } from "../league/NoEspnLeague";
import { LeaguePictures } from "../league/team-pictures";
import { Empty } from "../site/Empty";
import { PageHeader } from "../site/PageHeader";
import type { LoadedLineup } from "../league/lineup-load";
import { loadKnownEspn } from "../site/espn-known";
import { Problem } from "../site/Problem";
import { Board } from "./Board";
import { leagueOf, useScores } from "./use-scores";

export interface SundayAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  /** Milliseconds since 1970 (tests pass a fixed clock). */
  readonly now?: () => number;
}

const LEAGUE_PAGE = "../league/";

/** A page with no scores to show yet: the site's usual header over one card. */
function Plain(props: { readonly children: JSX.Element }): JSX.Element {
  return (
    <div class="ots-frame">
      <PageHeader page={null} heading="Sunday on the TV" help="sunday" />
      <div class="ots-page">{props.children}</div>
    </div>
  );
}

function ToLeague(props: { readonly heading: string; readonly words: string }): JSX.Element {
  return (
    <Plain>
      <Empty heading={props.heading} action={{ label: "Open League", href: LEAGUE_PAGE }}>
        {props.words}
      </Empty>
    </Plain>
  );
}

/** Whether a failed read of an ESPN league is only a season not begun: its league page was
 * read and says so (there are no weekly numbers to have before then). */
function useNotBegun(props: SundayAppProps, token: string, leagueId: string | null): boolean {
  const [early, setEarly] = useState(false);
  const { fetch, serverUrl } = props;
  useEffect(() => {
    if (leagueId === null) return;
    let live = true;
    void loadKnownEspn(fetch, serverUrl, token).then((known) => {
      const one = known.find((league) => league.leagueId === leagueId);
      if (live) setEarly(one?.read === true && !one.drafted);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, leagueId]);
  return early;
}

/** The week's games and your team, from an answer that has them. */
function gamesOf(loaded: LoadedLineup): {
  around?: AroundOut | undefined;
  teamId?: string | undefined;
} {
  return loaded.kind === "ok" ? loaded.lineup : {};
}

export function SundayApp(props: SundayAppProps): JSX.Element {
  const { storage, serverUrl, fetch } = props;
  const now = props.now ?? Date.now;
  const [token] = useState(() => loadRemembered(storage).token);
  const [platform] = useState(() => loadPlatform(storage));
  const leagueId = leagueOf(storage, platform);
  const read = useScores({ serverUrl, storage, fetch, token, platform, now });
  const { loaded } = read;
  const failed = loaded?.kind === "problem" && platform === "espn" ? leagueId : null;
  const early = useNotBegun(props, token, failed);
  if (leagueId === null) {
    return <ToLeague heading="Choose your league first" words="Pick it on the League page once." />;
  }
  if (loaded === null) {
    return (
      <Plain>
        <p role="status">Reading this week's scores…</p>
      </Plain>
    );
  }
  if (loaded.kind === "needs-key") {
    return <ToLeague heading="Sign in to see your league" words="Sign in on the League page." />;
  }
  if (loaded.kind === "problem" || loaded.kind === "stale") {
    const who = { storage, token, early, onRetry: read.restart };
    return <NoScores loaded={loaded} {...who} />;
  }
  const { around, teamId } = gamesOf(loaded);
  if (around === undefined) {
    return (
      <ToLeague heading="No scores yet" words="There are no games to show for this week yet." />
    );
  }
  return (
    <LeaguePictures
      serverUrl={serverUrl}
      storage={storage}
      fetch={fetch}
      token={token}
      platform={platform}
      leagueId={leagueId}
      epoch={0}
    >
      <Board
        around={around}
        mine={teamId}
        now={now}
        age={ageLine(read, around.asOf ?? null, now())}
        back={
          <a class="ot-btn" href={LEAGUE_PAGE}>
            Back to League
          </a>
        }
      />
    </LeaguePictures>
  );
}

/** Why there are no scores, and the way on. */
function NoScores(props: {
  readonly loaded: Extract<LoadedLineup, { kind: "problem" | "stale" }>;
  readonly early: boolean;
  readonly storage: TextStore;
  readonly token: string;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded, early, storage, token, onRetry } = props;
  if (loaded.kind === "problem" && early) {
    return <ToLeague heading="No scores yet" words={BEFORE_WEEK_ONE} />;
  }
  // The season over, or not begun, or a read a week behind: the server's own words.
  if (loaded.kind === "stale") {
    return <ToLeague heading="No scores yet" words={loaded.message} />;
  }
  return (
    <Plain>
      {loaded.message === ESPN_404 ? (
        <NoEspnLeague heading={UNREAD_HEADING} {...{ storage, token, onRetry }} />
      ) : (
        <Problem page what="the scores" message={loaded.message} onRetry={onRetry} />
      )}
    </Plain>
  );
}

/** How old the scores are, where that needs saying: the connection is lost, or ESPN's are
 * from the last visit there. */
function ageLine(
  read: { readonly failed: boolean; readonly arrivedAt: number | null },
  asOf: string | null,
  now: number,
): string | null {
  if (read.failed && read.arrivedAt !== null) {
    return `No connection. Scores from ${sinceText(read.arrivedAt, now)}.`;
  }
  return asOf === null ? null : asOfWords(asOf, now);
}
