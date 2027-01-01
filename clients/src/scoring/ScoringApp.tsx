/**
 * What your league's scoring changes (issue #2138), at /app/scoring/: the Board's order for
 * your league beside its order for a usual one. Nothing here is advice to buy anyone.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Loading } from "../league/Loading";
import { PlayerOpener } from "../player/Tap";
import { hasSavedLeague, type LeagueSetup } from "../site/league-setup";
import { loadSetupWithLeague } from "../site/league-link";
import { LeagueBar, type LeagueBarProps } from "../site/LeagueBar";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { PicturesFrom } from "../ui/pics";
import { SiteFooter } from "../ui/SiteNav";
import { changes, differences, formats } from "./changes";
import { Report } from "./Report";
import { useBoard, useLeftOut, type Asking } from "./use-boards";
import { notCounted, standIn, USUAL } from "./words";

export interface ScoringAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueBarProps["fetch"];
}

export function ScoringApp(props: ScoringAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState(() => loadSetupWithLeague(storage));
  const [locked, setLocked] = useState<boolean | null>(null);
  const signedOut = useSignedOut(token, locked !== null);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setSetup(loadSetupWithLeague(storage));
    setToken(key);
    setLocked(null);
  };
  if (signedOut) {
    return <SignInPage page="scoring" wrongKey={locked === true} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PicturesFrom platform="sleeper">
          <PageHeader
            page="scoring"
            back
            heading="Your scoring"
            line="Who is worth more or less in your league than usual."
          />
          <LeagueBar
            chip
            setup={setup}
            onChange={setSetup}
            storage={storage}
            serverUrl={props.serverUrl}
            token={token}
            fetch={props.fetch}
          />
          <div class="ots-page">
            <Scored
              serverUrl={props.serverUrl}
              token={token}
              fetch={props.fetch}
              storage={storage}
              setup={setup}
              onLock={setLocked}
            />
          </div>
          <SiteFooter />
        </PicturesFrom>
      </PlayerOpener>
    </div>
  );
}

interface ScoredProps extends Asking {
  readonly storage: TextStore;
  readonly setup: LeagueSetup;
  readonly onLock: (wrongKey: boolean) => void;
}

function Scored(props: ScoredProps): JSX.Element {
  const { setup, storage } = props;
  const known = setup.source.kind !== "typed" || hasSavedLeague(storage);
  const differs = known ? differences(setup) : [];
  const wanted = differs.length === 0 ? null : formats(setup);
  const league = useBoard(props, wanted?.league ?? null);
  const usual = useBoard(props, wanted?.usual ?? null);
  const left = useLeftOut(props, setup.source.kind === "sleeper" ? setup.source.id : null);
  if (!known) {
    return (
      <p class="ots-card">
        Choose your league above, or set its settings, to see what they change.
      </p>
    );
  }
  return (
    <>
      <section class="ots-card osg-card" aria-labelledby="osg-differs-title">
        <h2 id="osg-differs-title">{differs.length === 0 ? "Your league" : "What is different"}</h2>
        {differs.length === 0 ? (
          <p>{USUAL}</p>
        ) : (
          <ul class="osg-differs">
            {differs.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        )}
        {left.length > 0 && <p class="osg-note">{notCounted(left)}</p>}
        {!setup.scoringChecked && (
          <p class="osg-note">ESPN's scoring isn't read: check it above.</p>
        )}
      </section>
      {wanted !== null && <Compared {...props} league={league} usual={usual} />}
    </>
  );
}

type Side = ReturnType<typeof useBoard>;

function Compared(
  props: ScoredProps & { readonly league: Side; readonly usual: Side },
): JSX.Element {
  const { league, usual } = props;
  const locked = [league.read, usual.read].find((r) => r?.kind === "needs-key");
  if (locked?.kind === "needs-key") {
    return <Locked wrongKey={locked.wrongKey} onLock={props.onLock} />;
  }
  for (const [side, what] of [
    [league, "your league's rankings"],
    [usual, "the usual rankings"],
  ] as const) {
    if (side.read?.kind === "problem") {
      return <Problem page what={what} message={side.read.message} onRetry={side.again} />;
    }
  }
  if (league.read?.kind !== "ok" || usual.read?.kind !== "ok") {
    return (
      <Loading shape="card" timed={false}>
        Ranking players both ways…
      </Loading>
    );
  }
  const notice = standIn(league.read.value);
  return (
    <>
      {notice !== null && <p class="osg-note">{notice}</p>}
      <Report changes={changes(league.read.value.players, usual.read.value.players)} />
    </>
  );
}
