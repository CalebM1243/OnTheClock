/**
 * Sunday on the TV (#2150): every matchup of the league, live, from the same answer the
 * Lineup tab reads. Nothing of the person's is drawn: no advice, no swaps, no claims, and
 * no mark on their own team.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { sinceText } from "../core/clock";
import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { asOfWords } from "../league/AroundLeague";
import { loadPlatform, type LeagueFetch } from "../league/load";
import { LeaguePictures } from "../league/team-pictures";
import { Empty } from "../site/Empty";
import { PageHeader } from "../site/PageHeader";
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

export function SundayApp(props: SundayAppProps): JSX.Element {
  const { storage, serverUrl, fetch } = props;
  const now = props.now ?? Date.now;
  const [token] = useState(() => loadRemembered(storage).token);
  const [platform] = useState(() => loadPlatform(storage));
  const leagueId = leagueOf(storage, platform);
  const read = useScores({ serverUrl, storage, fetch, token, platform, now });
  const { loaded } = read;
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
  if (loaded.kind === "problem") {
    return (
      <Plain>
        <Problem page what="the scores" message={loaded.message} onRetry={read.restart} />
      </Plain>
    );
  }
  const around = loaded.kind === "ok" ? loaded.lineup.around : undefined;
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
