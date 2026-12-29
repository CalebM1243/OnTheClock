/**
 * Score corrections (issue #2220), at /app/corrections/: what the NFL changed after a week
 * was over, and what that did to your own matchups.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { CorrectionsOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { loadChoice } from "../league/choice";
import { Loading } from "../league/Loading";
import type { LeagueFetch } from "../league/load";
import { PlayerOpener } from "../player/Tap";
import { Icon } from "../site/Icon";
import { loadSetupWithLeague } from "../site/league-link";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { PicturesFrom } from "../ui/pics";
import { SiteFooter } from "../ui/SiteNav";
import { EspnChanges, Players, YourLeagues } from "./Lists";
import { loadCorrections, type Answered, type Asking, type Scoring } from "./load";
import { ESPN_MAY_DIFFER, NO_COPY, NONE_YET, noneKept } from "./words";

export interface CorrectionsAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

export function CorrectionsApp(props: CorrectionsAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [locked, setLocked] = useState<boolean | null>(null);
  const signedOut = useSignedOut(token, locked !== null);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setLocked(null);
  };
  if (signedOut) {
    return <SignInPage page="corrections" wrongKey={locked === true} onKey={useKey} />;
  }
  const setup = loadSetupWithLeague(storage);
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PicturesFrom platform="sleeper">
          <PageHeader
            page="corrections"
            back
            heading="Score corrections"
            line="What the NFL changed after a week was over."
          />
          <div class="ots-page">
            <EspnChanges serverUrl={props.serverUrl} token={token} fetch={props.fetch} />
            <Week
              serverUrl={props.serverUrl}
              token={token}
              fetch={props.fetch}
              username={loadChoice(storage)?.username ?? ""}
              scoring={setup.scoring}
              espn={setup.source.kind === "espn"}
              onLock={setLocked}
            />
          </div>
          <SiteFooter />
        </PicturesFrom>
      </PlayerOpener>
    </div>
  );
}

interface WeekProps extends Asking {
  readonly username: string;
  readonly scoring: Scoring;
  readonly espn: boolean;
  readonly onLock: (wrongKey: boolean) => void;
}

function Week(props: WeekProps): JSX.Element {
  const { serverUrl, token, fetch, scoring } = props;
  const [week, setWeek] = useState<number | null>(null);
  const [found, setFound] = useState<Answered<CorrectionsOut> | null>(null);
  const [attempt, setAttempt] = useState(0);
  // Kept while another week loads, so the picker stays and keeps its focus.
  const [weeks, setWeeks] = useState<readonly number[]>([]);
  useEffect(() => {
    let live = true;
    setFound(null);
    void loadCorrections({ serverUrl, token, fetch }, week, scoring).then((read) => {
      if (!live) return;
      if (read.kind === "ok") setWeeks(read.value.weeks);
      setFound(read);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, token, fetch, scoring, week, attempt]);
  const shown = week ?? (found?.kind === "ok" ? found.value.week : null);
  return (
    <>
      {weeks.length > 1 && <Steps weeks={weeks} week={shown} onWeek={setWeek} />}
      <Found {...props} found={found} onRetry={() => setAttempt((n) => n + 1)} />
    </>
  );
}

/** `‹ Week 15 ›`, over the weeks that have corrections kept. */
function Steps(props: {
  readonly weeks: readonly number[];
  readonly week: number | null;
  readonly onWeek: (week: number) => void;
}): JSX.Element {
  const inOrder = [...props.weeks].sort((a, b) => a - b);
  const week = props.week ?? inOrder[inOrder.length - 1] ?? 0;
  const at = inOrder.indexOf(week);
  const step = (to: number | undefined, name: "Week before" | "Week after"): JSX.Element => (
    <button
      type="button"
      class="ot-btn"
      aria-label={name}
      disabled={to === undefined}
      onClick={() => to !== undefined && props.onWeek(to)}
    >
      <Icon name={name === "Week before" ? "chevron-left" : "chevron-right"} />
    </button>
  );
  return (
    <div class="osc-week">
      {step(inOrder[at - 1], "Week before")}
      <strong aria-live="polite">Week {week}</strong>
      {step(inOrder[at + 1], "Week after")}
    </div>
  );
}

function Found(
  props: WeekProps & {
    readonly found: Answered<CorrectionsOut> | null;
    readonly onRetry: () => void;
  },
): JSX.Element {
  const { found } = props;
  if (found === null) {
    return (
      <Loading shape="card" timed={false}>
        Reading the corrections…
      </Loading>
    );
  }
  if (found.kind === "needs-key") {
    return <Locked wrongKey={found.wrongKey} onLock={props.onLock} />;
  }
  if (found.kind !== "ok") {
    return <Problem page what="the corrections" message={found.message} onRetry={props.onRetry} />;
  }
  return <Told {...props} answer={found.value} />;
}

function Told(props: WeekProps & { readonly answer: CorrectionsOut }): JSX.Element {
  const { answer, username } = props;
  const { week, players } = answer;
  if (week === null) return <p class="ots-card">{noneKept(new Date())}</p>;
  if (!answer.copied) return <p class="ots-card">{NO_COPY}</p>;
  return (
    <>
      <p class="osc-note">{props.espn ? ESPN_MAY_DIFFER : "From Sleeper's numbers."}</p>
      {players.length === 0 ? (
        <p class="ots-card">{NONE_YET}</p>
      ) : (
        <>
          {username === "" ? (
            <p class="ots-card">
              Choose your Sleeper league on the <a href="/app/league/">League page</a> to see what
              changed for you.
            </p>
          ) : (
            <YourLeagues
              serverUrl={props.serverUrl}
              token={props.token}
              fetch={props.fetch}
              username={username}
              week={week}
            />
          )}
          <Players players={players} />
        </>
      )}
    </>
  );
}
