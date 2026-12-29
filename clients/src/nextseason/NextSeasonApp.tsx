/**
 * The early picks page (issue #2260): who goes first in next season's drafts so far, beside
 * where each went this season and how he finished. Sleeper's numbers only: no advice and no
 * value of ours.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { EarlyPicksOut, EarlyPlayer } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Loading } from "../league/Loading";
import { PlayerOpener, Tap } from "../player/Tap";
import { KeyForm } from "../site/KeyForm";
import { PICKS_URL } from "../site/PicksCredit";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { type EarlyFetch, keptLeague, loadEarly, type Loaded, type Scoring } from "./load";
import { PickList } from "./PickList";
import { day } from "./words";

export interface NextSeasonAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: EarlyFetch;
}

const HERE = "/app/next-season/";
const SCORING: readonly { readonly id: Scoring; readonly label: string }[] = [
  { id: "ppr", label: "PPR" },
  { id: "half", label: "Half PPR" },
  { id: "std", label: "Standard" },
];
const POSITIONS = ["All", "QB", "RB", "WR", "TE", "K", "DEF"] as const;

/** The list for what is asked; `null` while the first one is on its way. */
function usePicks(
  props: NextSeasonAppProps,
  token: string,
  scoring: Scoring,
  superflex: boolean,
  attempt: number,
): Loaded | null {
  const { serverUrl, storage, fetch } = props;
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  useEffect(() => {
    let live = true;
    // A list already shown stays until the new one arrives, so the pressed choice stays put.
    setLoaded((shown) => (shown?.kind === "ok" ? shown : null));
    void loadEarly(fetch, serverUrl, token, { scoring, superflex }, keptLeague(storage)).then(
      (result) => {
        if (live) setLoaded(result);
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, storage, token, scoring, superflex, attempt]);
  return loaded;
}

export function NextSeasonApp(props: NextSeasonAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [scoring, setScoring] = useState<Scoring>("ppr");
  const [superflex, setSuperflex] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const loaded = usePicks(props, token, scoring, superflex, attempt);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setAttempt((n) => n + 1);
  };
  const signedOut = useSignedOut(token, loaded?.kind === "needs-key");
  if (signedOut) {
    const wrong = loaded?.kind === "needs-key" && loaded.wrongKey;
    return <SignInPage page="next-season" wrongKey={wrong} onKey={useKey} current={HERE} />;
  }
  const season = loaded?.kind === "ok" ? loaded.picks.season : "next season";
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PageHeader
          page="next-season"
          heading={`The first 200 picks of ${season}`}
          line="From early drafts on Sleeper. It will move a lot."
        />
        {loaded === null && <Loading shape="rows">Loading the picks…</Loading>}
        {loaded?.kind === "needs-key" && <KeyForm wrongKey={loaded.wrongKey} onKey={useKey} />}
        {loaded?.kind === "problem" && (
          <Problem
            page
            what="early picks"
            message={loaded.message}
            onRetry={() => setAttempt((n) => n + 1)}
          />
        )}
        {loaded?.kind === "ok" && (
          <Picks
            picks={loaded.picks}
            scoring={scoring}
            onScoring={setScoring}
            superflex={superflex}
            onSuperflex={setSuperflex}
          />
        )}
        <SiteFooter current={HERE} />
      </PlayerOpener>
    </div>
  );
}

function Chips(props: {
  readonly label: string;
  readonly choices: readonly { readonly id: string; readonly label: string }[];
  readonly chosen: string;
  readonly onPick: (id: string) => void;
}): JSX.Element {
  return (
    <div class="ot-chips" role="group" aria-label={props.label}>
      {props.choices.map((choice) => (
        <button
          key={choice.id}
          type="button"
          class="otns-chip"
          aria-pressed={props.chosen === choice.id}
          onClick={() => props.onPick(choice.id)}
        >
          {choice.label}
        </button>
      ))}
    </div>
  );
}

interface PicksProps {
  readonly picks: EarlyPicksOut;
  readonly scoring: Scoring;
  readonly onScoring: (scoring: Scoring) => void;
  readonly superflex: boolean;
  readonly onSuperflex: (superflex: boolean) => void;
}

function Picks(props: PicksProps): JSX.Element {
  const { picks } = props;
  const [position, setPosition] = useState<string>("All");
  const yours = new Set(picks.yours);
  const shown = picks.players.filter((p) => position === "All" || p.position === position);
  return (
    <div class="ots-page otns-page">
      <Notes picks={picks} />
      <div class="otns-bar">
        <Chips
          label="Scoring"
          choices={SCORING}
          chosen={props.scoring}
          onPick={(id) => props.onScoring(id as Scoring)}
        />
        <div class="ot-chips" role="group" aria-label="League format">
          <button
            type="button"
            aria-pressed={props.superflex}
            onClick={() => props.onSuperflex(!props.superflex)}
          >
            Superflex
          </button>
        </div>
        <Chips
          label="Position"
          choices={POSITIONS.map((p) => ({ id: p, label: p }))}
          chosen={position}
          onPick={setPosition}
        />
      </div>
      {position === "All" && picks.lastRead && <Movers picks={picks} yours={yours} />}
      {picks.picksFrom === "ffc" && picks.players.length === 0 ? (
        <p class="ots-card" role="status">
          The picks come once {picks.season} drafts start, about June.
        </p>
      ) : (
        <PickList players={shown} picks={picks} yours={yours} />
      )}
    </div>
  );
}

function Notes(props: { readonly picks: EarlyPicksOut }): JSX.Element {
  const { picks } = props;
  return (
    <div class="otns-notes">
      <p class="ots-meaning">
        Average pick in {picks.season} drafts, from{" "}
        {picks.picksFrom === "ffc" ? <a href={PICKS_URL}>{picks.source}</a> : picks.source}.{" "}
        {picks.since === null
          ? "Changes from week to week show after a week."
          : `Arrows count places since ${day(picks.since)}.`}
        {!picks.finishFinal && ` ${picks.lastSeason} finishes count the games played so far.`}
      </p>
      {!picks.lastRead && (
        <p class="ots-status" role="status">
          We couldn't read {picks.lastSeason} right now, so its picks and finishes are missing.
        </p>
      )}
      {picks.boardReady && (
        <p class="ots-meaning">
          <a href="/app/board/">The Board has {picks.season} points now</a>
        </p>
      )}
    </div>
  );
}

function Movers(props: {
  readonly picks: EarlyPicksOut;
  readonly yours: ReadonlySet<string>;
}): JSX.Element | null {
  const { picks } = props;
  if (picks.risers.length === 0 && picks.fallers.length === 0) return null;
  return (
    <div class="otns-movers">
      <MoverCard title="Biggest risers since last August" players={picks.risers} {...props} />
      <MoverCard title="Biggest fallers since last August" players={picks.fallers} {...props} />
    </div>
  );
}

function MoverCard(props: {
  readonly title: string;
  readonly players: readonly EarlyPlayer[];
  readonly picks: EarlyPicksOut;
  readonly yours: ReadonlySet<string>;
}): JSX.Element | null {
  if (props.players.length === 0) return null;
  return (
    <section class="ots-card">
      <h2>{props.title}</h2>
      <ol class="otns-mover-list">
        {props.players.map((p) => (
          <li key={p.playerId} class="ot-taps">
            <Tap player={p} size="s" />
            <span class="otns-name">
              {p.name}
              {props.yours.has(p.playerId) && <em class="otns-yours">Yours</em>}
            </span>
            <span class="otns-went">
              pick {p.lastPlace} to {p.place}
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}
