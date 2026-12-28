/**
 * Your career (issue #2224), at /app/career/: every Sleeper league and season you have
 * played. Your own only: it is not a page to look anyone up.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { Career } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { loadChoice, loadPlatform } from "../league/choice";
import { Loading } from "../league/Loading";
import type { LeagueFetch } from "../league/load";
import { PlayerOpener } from "../player/Tap";
import { ShareButton } from "../share/OpenShare";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import type { Asking } from "./load";
import { Leagues, Numbers, Seasons, Shelf, Taken } from "./Sections";
import { useCareer } from "./use-career";
import { ESPN_ONLY, headline, NO_NAME } from "./words";

export interface CareerAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

export function CareerApp(props: CareerAppProps): JSX.Element {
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
    return <SignInPage page="career" wrongKey={locked === true} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PageHeader
          page="career"
          heading="Your career"
          line="Every league and season you have played."
        />
        <div class="ots-page">
          <Read
            serverUrl={props.serverUrl}
            token={token}
            fetch={props.fetch}
            username={loadChoice(storage)?.username ?? ""}
            espn={loadPlatform(storage) === "espn"}
            onLock={setLocked}
          />
        </div>
        <SiteFooter />
      </PlayerOpener>
    </div>
  );
}

function Read(
  props: Asking & {
    readonly username: string;
    readonly espn: boolean;
    readonly onLock: (wrongKey: boolean) => void;
  },
): JSX.Element {
  const { found, again } = useCareer(props, props.username);
  if (found === null) {
    return (
      <Loading shape="card" timed={false}>
        Reading your leagues…
      </Loading>
    );
  }
  if (found.kind === "needs-key") {
    return <Locked wrongKey={found.wrongKey} onLock={props.onLock} />;
  }
  if (found.kind !== "ok") {
    return <Problem page what="your career" message={found.message} onRetry={again} />;
  }
  return <Told career={found.career} espn={props.espn} onRetry={again} />;
}

function Told(props: {
  readonly career: Career;
  readonly espn: boolean;
  readonly onRetry: () => void;
}): JSX.Element {
  const { career } = props;
  const { totals, leagues } = career;
  if (career.name === null) {
    return (
      <p class="ots-card">
        {props.espn ? ESPN_ONLY : NO_NAME} <a href="/app/league/">Go to League</a>
      </p>
    );
  }
  const reading = career.read < career.total;
  return (
    <>
      {(reading || career.stopped) && (
        <p role="status">
          {career.read} of {career.total} leagues read.
          {career.stopped && (
            <>
              {" "}
              Sleeper stopped answering.{" "}
              <button type="button" class="ot-btn" onClick={props.onRetry}>
                Try again
              </button>
            </>
          )}
        </p>
      )}
      {totals === null || totals === undefined || leagues === undefined ? null : career.total ===
        0 ? (
        <p class="ots-card">No Sleeper leagues found for {career.name}.</p>
      ) : (
        <>
          <p class="ocr-headline">{headline(totals)}</p>
          <Numbers totals={totals} />
          {!reading && (
            <ShareButton
              load={() => import("./ShareCareer").then((m) => m.CareerSheet)}
              sheet={{ totals, leagues }}
            />
          )}
          <Shelf leagues={leagues} />
          <Seasons totals={totals} />
          <Taken players={totals.taken} />
          <Leagues leagues={leagues} totals={totals} />
        </>
      )}
    </>
  );
}
