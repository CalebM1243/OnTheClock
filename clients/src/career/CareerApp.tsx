/**
 * Your career (issue #2224), at /app/career/: every Sleeper league and season you have
 * played, and the ESPN seasons whose games are saved for you (#2537). Your own only: it is not a page to look anyone up.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { Career, CareerTotals, EspnCareerLeague } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { loadChoice } from "../league/choice";
import { Loading } from "../league/Loading";
import type { LeagueFetch } from "../league/load";
import { PlayerOpener } from "../player/Tap";
import { ShareButton } from "../share/OpenShare";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { PicturesFrom } from "../ui/pics";
import { SiteFooter } from "../ui/SiteNav";
import { espnTitles, type EspnTitle } from "./espn";
import type { Asking, EspnLoaded } from "./load";
import { EspnNumbers, Leagues, Numbers, Seasons, Shelf, Taken } from "./Sections";
import { useCareer, useEspnCareer } from "./use-career";
import { ADD_SLEEPER, hasTitle, headline, NO_NAME, nothingYet } from "./words";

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
        <PicturesFrom platform="sleeper">
          <PageHeader page="career" heading="Your career" line="Your leagues, season by season." />
          <div class="ots-page">
            <Read
              serverUrl={props.serverUrl}
              token={token}
              fetch={props.fetch}
              username={loadChoice(storage)?.username ?? ""}
              onLock={setLocked}
            />
          </div>
          <SiteFooter />
        </PicturesFrom>
      </PlayerOpener>
    </div>
  );
}

function Read(
  props: Asking & { readonly username: string; readonly onLock: (wrongKey: boolean) => void },
): JSX.Element {
  const { found, again } = useCareer(props, props.username);
  const espn = useEspnCareer(props);
  if (found === null || espn.found === null) {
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
  return <Told career={found.career} onRetry={again} espn={espn.found} onEspnRetry={espn.again} />;
}

interface ToldProps {
  readonly career: Career;
  readonly onRetry: () => void;
  readonly espn: EspnLoaded;
  readonly onEspnRetry: () => void;
}

function Told(props: ToldProps): JSX.Element {
  const { career } = props;
  if (career.name === null && props.espn.kind === "ok" && props.espn.leagues.length === 0) {
    return (
      <p class="ots-card">
        {NO_NAME} <a href="/app/league/">Go to League</a>
      </p>
    );
  }
  return (
    <>
      {(career.read < career.total || career.stopped) && (
        <Progress career={career} onRetry={props.onRetry} />
      )}
      {career.name !== null && career.total === 0 && (
        <p class="ots-card">No Sleeper leagues found for {career.name}.</p>
      )}
      <Mine {...props} />
      {career.name === null && (
        <p class="ots-card">
          {ADD_SLEEPER} <a href="/app/league/">Go to League</a>
        </p>
      )}
    </>
  );
}

/** The numbers, the share button and the leagues, of whichever sites there are. */
function Mine(props: ToldProps): JSX.Element {
  const { career } = props;
  const espn = props.espn.kind === "ok" ? props.espn.leagues : [];
  const leagues = career.leagues ?? [];
  // Sleeper's numbers, when there is a name with leagues under it.
  const totals = career.total === 0 ? null : (career.totals ?? null);
  // Only once a league has been counted: a card of zeros says nothing (#2672).
  const counted = totals !== null && totals.leagues > 0 ? totals : null;
  const read = career.read >= career.total;
  const titles = espnTitles(espn);
  // With no Sleeper record, a shelf only where there is something on it: "None" isn't known.
  const shelf = counted === null && (titles.length > 0 || hasTitle(leagues));
  return (
    <>
      {counted !== null && <Headline totals={counted} espnTitles={titles.length} />}
      {totals !== null && counted === null && read && (
        <p class="ots-card">{nothingYet(leagues, totals, career.older)}</p>
      )}
      {props.espn.kind !== "ok" && (
        <p role="status">
          Your ESPN seasons didn't load.{" "}
          <button type="button" class="ot-btn" onClick={props.onEspnRetry}>
            Try again
          </button>
        </p>
      )}
      {espn.length > 0 && <EspnNumbers leagues={espn} />}
      {(counted !== null || espn.length > 0) && read && (
        <Share totals={counted} leagues={counted === null ? [] : leagues} espn={espn} />
      )}
      {counted !== null && <Past totals={counted} leagues={leagues} espn={titles} />}
      {shelf && <Shelf leagues={leagues} espn={titles} />}
      {(totals !== null || espn.length > 0) && (
        <Leagues
          leagues={leagues}
          totals={counted}
          espn={espn}
          older={career.older}
          linkAs={counted === null ? career.name : null}
        />
      )}
    </>
  );
}

function Headline(props: { readonly totals: CareerTotals; readonly espnTitles: number }) {
  const { totals, espnTitles } = props;
  return (
    <>
      <p class="ocr-headline">{headline({ ...totals, titles: totals.titles + espnTitles })}</p>
      <Numbers totals={totals} espnTitles={espnTitles} />
    </>
  );
}

function Progress(props: { readonly career: Career; readonly onRetry: () => void }): JSX.Element {
  const { career } = props;
  return (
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
  );
}

function Share(props: {
  readonly totals: CareerTotals | null;
  readonly leagues: NonNullable<Career["leagues"]>;
  readonly espn: readonly EspnCareerLeague[];
}): JSX.Element {
  return (
    <ShareButton
      load={() => import("./ShareCareer").then((m) => m.CareerSheet)}
      sheet={{ totals: props.totals, leagues: props.leagues, espn: props.espn }}
    />
  );
}

/** What only Sleeper can say: titles, final records and draft picks. */
function Past(props: {
  readonly totals: CareerTotals;
  readonly leagues: NonNullable<Career["leagues"]>;
  readonly espn: readonly EspnTitle[];
}): JSX.Element {
  return (
    <>
      <Shelf leagues={props.leagues} espn={props.espn} />
      <Seasons totals={props.totals} />
      <Taken players={props.totals.taken} />
    </>
  );
}
