/**
 * Injury luck (issue #2311): what players out hurt cost each team over the finished
 * regular-season weeks. It describes; it forecasts and advises nothing (docs/LUCK.md).
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { InjuredPlayerOut, InjuryLuckOut, InjuryTeamOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { Tap, TapName } from "../player/Tap";
import { Problem } from "../site/Problem";
import { TeamTap } from "./TeamTap";
import { BeforeWeekOne } from "./BeforeWeekOne";
import { loadInjuries, type LoadedInjuries } from "./injury-load";
import { aboutPoints, placeWords, weeksWords } from "./injury-words";
import { usernameFor, type LeagueFetch, type Platform } from "./load";
import { Loading } from "./Loading";
import { teamLabel } from "./names";
import { NeedsKey } from "./NeedsKey";
import { Stale } from "./Stale";
import { Figure, TeamRow } from "./TeamRow";

export interface InjuryLuckProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly storage: TextStore;
}

type Label = (team: number) => string;

export function InjuryLuck(props: InjuryLuckProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, storage } = props;
  const [loaded, setLoaded] = useState<LoadedInjuries | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    const username = usernameFor(storage, leagueId);
    void loadInjuries(fetch, serverUrl, token, platform, leagueId, username).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  if (loaded === null) return <Loading>Reading the season's injuries…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") {
    return loaded.waiting === true ? (
      <BeforeWeekOne page="injuries" message={loaded.message} />
    ) : (
      <Stale message={loaded.message} />
    );
  }
  if (loaded.kind !== "ok") {
    return (
      <Problem
        page
        what="injury luck"
        message={loaded.message}
        onRetry={() => setAttempt((n) => n + 1)}
      />
    );
  }
  return <InjuryView luck={loaded.luck} />;
}

export function InjuryView(props: { readonly luck: InjuryLuckOut }): JSX.Element {
  const { luck } = props;
  const names = Object.fromEntries(luck.teams.map((t) => [String(t.team), t.name ?? undefined]));
  const label: Label = (team) => teamLabel(names, team);
  const mine = luck.teams.find((t) => t.team === luck.mine);
  // Nothing lost yet: one card, not twelve teams level on zero (#2671).
  if (luck.teams.every((t) => t.points === 0)) {
    return (
      <>
        <Lead luck={luck} mine={mine} label={label} />
        <Fine luck={luck} nobody />
      </>
    );
  }
  return (
    <>
      <Lead luck={luck} mine={mine} label={label} />
      <EveryTeam luck={luck} label={label} />
      {luck.worst !== null && <Unluckiest luck={luck} label={label} />}
      <Fine luck={luck} />
    </>
  );
}

function Lead(props: {
  readonly luck: InjuryLuckOut;
  readonly mine: InjuryTeamOut | undefined;
  readonly label: Label;
}): JSX.Element {
  const { luck, mine } = props;
  const shown = mine ?? luck.teams[0];
  const nobody = luck.teams.every((t) => t.points === 0);
  const none =
    luck.weeks.length === 0
      ? "This fills in as the season goes on."
      : "No team has lost points to injuries yet.";
  return (
    <section class="ots-card otl-wide otij" aria-labelledby="otij-title">
      <h2 id="otij-title" data-page-heading>
        Injury luck
      </h2>
      {shown === undefined || nobody ? (
        <>
          <p>{none}</p>
          <p>
            <a href="#lineup">Open your lineup</a>
          </p>
        </>
      ) : (
        <>
          <p class="otij-big" aria-hidden="true">
            {Math.round(shown.points)}
          </p>
          <p class="otij-said">
            {`Injuries cost ${mine === undefined ? props.label(shown.team) : "you"} ` +
              `${aboutPoints(shown.points)}, ${placeWords(shown.place, luck.teams.length)}.`}
          </p>
          <Players players={shown.players} />
          <TooFew players={shown.tooFew} />
        </>
      )}
    </section>
  );
}

function Players(props: { readonly players: readonly InjuredPlayerOut[] }): JSX.Element | null {
  if (props.players.length === 0) return null;
  return (
    <ul class="otl-rows otij-players">
      {props.players.map((p) => (
        <li class="ot-taps" key={p.playerId}>
          <Tap player={p} />
          <span class="otl-team-words">
            <strong class="otl-team-name">{p.name}</strong>{" "}
            <span class="otij-when">{`${p.position ?? "?"} · out ${weeksWords(p.weeks)}`}</span>
          </span>{" "}
          <span class="otl-team-right">
            <Figure under="pts">{Math.round(p.points)}</Figure>
          </span>
        </li>
      ))}
    </ul>
  );
}

function TooFew(props: { readonly players: readonly InjuredPlayerOut[] }): JSX.Element | null {
  if (props.players.length === 0) return null;
  return (
    <p class="otij-few">
      Too few games to say, so not counted:{" "}
      {props.players.map((p, i) => (
        <span key={p.playerId}>
          {i > 0 && ", "}
          <TapName player={p} />
        </span>
      ))}
      .
    </p>
  );
}

function EveryTeam(props: { readonly luck: InjuryLuckOut; readonly label: Label }): JSX.Element {
  const [open, setOpen] = useState<number | null>(null);
  const most = Math.max(...props.luck.teams.map((t) => t.points), 1);
  return (
    <section class="ots-card otij" aria-labelledby="otij-all">
      <h2 id="otij-all">Every team</h2>
      <ol class="otij-teams">
        {props.luck.teams.map((t) => (
          <li key={t.team}>
            <button
              type="button"
              class="otij-team"
              aria-expanded={open === t.team}
              onClick={() => setOpen(open === t.team ? null : t.team)}
            >
              <TeamRow
                team={t.team}
                name={props.label(t.team)}
                mine={t.team === props.luck.mine}
                place={t.place}
                right={<Figure under="pts">{Math.round(t.points)}</Figure>}
              >
                <span class="otij-bar" aria-hidden="true">
                  <span style={{ width: `${(100 * t.points) / most}%` }} />
                </span>
              </TeamRow>
            </button>
            {open === t.team && (
              <div class="otij-open">
                {t.players.length === 0 && <p>No points lost to injuries.</p>}
                <Players players={t.players} />
                <TooFew players={t.tooFew} />
              </div>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}

function Unluckiest(props: { readonly luck: InjuryLuckOut; readonly label: Label }): JSX.Element {
  const worst = props.luck.worst;
  if (worst === null) return <></>;
  const name = props.label(worst.team);
  return (
    <section class="ots-card otij" aria-labelledby="otij-worst">
      <h2 id="otij-worst">The unluckiest week</h2>
      <p class="otij-worst">
        <TeamTap team={worst.team} name={name} size="l" alone />
        <span>{`${name} lost ${aboutPoints(worst.points)} to injuries in week ${worst.week}.`}</span>
      </p>
    </section>
  );
}

function Fine(props: {
  readonly luck: InjuryLuckOut;
  /** Nothing was lost: what was counted, not what the files hold. */
  readonly nobody?: boolean;
}): JSX.Element {
  const { luck, nobody = false } = props;
  return (
    <div class="otij-fine otl-wide">
      {luck.weeks.length > 0 && (
        <p>
          {`Counted over ${weeksWords(luck.weeks)}: what a hurt player usually scored, less what a ` +
            "free player at his position scored that week, and only if he would have started. It " +
            "says what happened, not what will."}
        </p>
      )}
      {!nobody && luck.missingWeeks.length > 0 && (
        <p>{`The injury files don't hold ${weeksWords(luck.missingWeeks)} yet.`}</p>
      )}
      {!nobody && luck.unmatched > 0 && (
        <p>{`${luck.matched} of ${luck.matched + luck.unmatched} players were found in the files.`}</p>
      )}
      <p>
        Injury reports and rosters come from{" "}
        <a href="https://github.com/nflverse/nflverse-data" rel="noreferrer">
          nflverse
        </a>{" "}
        (CC BY 4.0).
      </p>
    </div>
  );
}
