/**
 * The record of the lineup advice (issue #2142), for the league chosen on the League page:
 * every swap advised in a finished week, what both players scored, and whether you made it.
 * Read-only.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AdviceRecordOut, AdviceWeekOut } from "../core/api.gen";
import { PlayerOpener, withNames } from "../player/Tap";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { chosenLeague, loadPlatform } from "../league/choice";
import { useEspnChoice } from "../league/espn-choice";
import type { LeagueFetch, Platform } from "../league/load";
import { Loading } from "../league/Loading";
import { Empty } from "../site/Empty";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { loadRecord, type LoadedRecord } from "./load";
import { Pickups } from "./Pickups";
import {
  STARTS_EMPTY,
  UNREAD,
  WAITING,
  headline,
  howSure,
  madeLine,
  missingLine,
  outLine,
  rest,
  swapLine,
  verdictWord,
} from "./words";

export interface RecordAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

const LEAGUE_HREF = "../league/";

interface League {
  readonly platform: Platform;
  readonly leagueId: string;
}

/** The league the League page is on; `null` while ESPN's is looked for, `"none"` without one. */
function useLeague(props: RecordAppProps, token: string): League | "none" | null {
  const { storage, serverUrl, fetch } = props;
  const platform = loadPlatform(storage);
  const espn = useEspnChoice({ serverUrl, storage, fetch, token, platform });
  if (platform === "espn") {
    if (espn.kind === "looking") return null;
    return espn.kind === "league" ? { platform, leagueId: espn.leagueId } : "none";
  }
  const kept = platform === "sleeper" ? chosenLeague(storage, platform) : null;
  return kept === null ? "none" : { platform, leagueId: kept.leagueId };
}

function useRecord(
  props: RecordAppProps,
  token: string,
  league: League | "none" | null,
  attempt: number,
): LoadedRecord | null {
  const { serverUrl, fetch } = props;
  const [loaded, setLoaded] = useState<LoadedRecord | null>(null);
  const { platform, leagueId } = typeof league === "object" && league !== null ? league : {};
  useEffect(() => {
    setLoaded(null);
    if (platform === undefined || leagueId === undefined) return undefined;
    let live = true;
    void loadRecord(fetch, serverUrl, token, platform, leagueId).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, platform, leagueId, attempt]);
  return loaded;
}

function Week({ week }: { readonly week: AdviceWeekOut }): JSX.Element {
  return (
    <section class="ots-card otrc-week">
      <h2>Week {week.week}</h2>
      {week.state === "waiting" && <p class="otrc-note">{WAITING}</p>}
      {week.state === "unread" && <p class="otrc-note">{UNREAD}</p>}
      {week.state === "graded" && week.swaps.length === 0 && (
        <p class="otrc-note">No swaps advised.</p>
      )}
      <ul class="otrc-swaps">
        {week.swaps.map((swap) => (
          <li key={swap.start.playerId}>
            <p class="otrc-line">{withNames(swapLine(swap), [swap.start, swap.sit])}</p>
            <span class="otrc-verdict">{swap.out ? "" : verdictWord(swap.verdict)}</span>
            <p class="otrc-made">{madeLine(swap)}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Record({ record }: { readonly record: AdviceRecordOut }): JSX.Element {
  const { total, weeks, missing } = record;
  if (weeks.length === 0) {
    return (
      <Empty heading="Nothing yet" action={{ label: "Open your league", href: LEAGUE_HREF }}>
        {STARTS_EMPTY}
      </Empty>
    );
  }
  return (
    <>
      {(total.advised > 0 || total.outReplaced > 0) && (
        <div class="ots-card otl-leadcard otrc-lead">
          <p class="otrc-total">{headline(total)}</p>
          <p class="otrc-note">{rest(total)}</p>
          {total.advised > 0 && <p class="otrc-note">{howSure(total)}</p>}
          {total.outReplaced > 0 && <p class="otrc-note">{outLine(total)}</p>}
        </div>
      )}
      <div class="otrc-weeks">
        {weeks.map((week) => (
          <Week key={week.week} week={week} />
        ))}
        {missing.length > 0 && <p class="otrc-note">{missingLine(missing)}</p>}
      </div>
    </>
  );
}

function Body(props: { readonly loaded: LoadedRecord; readonly onRetry: () => void }): JSX.Element {
  const { loaded } = props;
  if (loaded.kind === "ok") return <Record record={loaded.record} />;
  const message = loaded.kind === "needs-key" ? "" : loaded.message;
  return <Problem page what="your record" message={message} onRetry={props.onRetry} />;
}

/** What stands under the title: the state of the read, then the record and its pickups. */
function Page(
  props: RecordAppProps & {
    readonly token: string;
    readonly league: League | "none" | null;
    readonly loaded: LoadedRecord | null;
    readonly onRetry: () => void;
  },
): JSX.Element {
  const { league, loaded } = props;
  if (league === "none") {
    return (
      <Empty heading="No league yet" action={{ label: "Open your league", href: LEAGUE_HREF }}>
        Choose your league on the League page first.
      </Empty>
    );
  }
  if (loaded === null || league === null) {
    return <Loading shape="rows">Reading your record…</Loading>;
  }
  const { serverUrl, storage, fetch, token } = props;
  return (
    <PlayerOpener platform={league.platform} {...{ serverUrl, storage, fetch, token }}>
      <div class="otrc-page">
        <Body loaded={loaded} onRetry={props.onRetry} />
        {loaded.kind === "ok" && (
          <Pickups
            serverUrl={props.serverUrl}
            fetch={props.fetch}
            token={props.token}
            platform={league.platform}
            leagueId={league.leagueId}
          />
        )}
      </div>
    </PlayerOpener>
  );
}

export function RecordApp(props: RecordAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [attempt, setAttempt] = useState(0);
  const league = useLeague(props, token);
  const loaded = useRecord(props, token, league, attempt);
  const needsKey = loaded?.kind === "needs-key";
  const signedOut = useSignedOut(token, needsKey, league !== "none");
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setToken(key);
    };
    return <SignInPage page="record" wrongKey={needsKey && loaded.wrongKey} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        title="Lineup record"
        line="Every swap we advised, and how it came out."
        help="record"
        back
      />
      <div class="ots-page">
        <Page
          {...props}
          token={token}
          league={league}
          loaded={loaded}
          onRetry={() => setAttempt((n) => n + 1)}
        />
      </div>
      <SiteFooter from="record" />
    </div>
  );
}
