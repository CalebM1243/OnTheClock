/**
 * The pre-draft scouting report: for the league chosen in "Your league" (a Sleeper league,
 * or an ESPN league the extension sent from its league page), see each leaguemate's draft habits from the
 * league's past drafts (only the ones that repeat year to year) and, for Sleeper, who
 * the model expects them to take in rounds 1-2. Read-only.
 */
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { Problem } from "../site/Problem";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { EarlyPick, LeaguemateReport, LikelyPick, ScoutingReport } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { ageText, type LeagueFetch, type Platform } from "../league/load";
import { LeagueBar } from "../site/LeagueBar";
import { loadSetupWithLeague } from "../site/league-link";
import { loadScouting, shareText, type Scouted } from "./load";
import { EmptyState, PageTitle } from "../site/PageTitle";
import { PageHeader } from "../site/PageHeader";
import { GetExtension } from "../ui/GetExtension";
import { PlayerPic } from "../ui/PlayerPic";
import { PlayerOpener, Tap, type TapPlayer } from "../player/Tap";
import { teamWash } from "../ui/team-colors";
import { SiteFooter } from "../ui/SiteNav";

export interface ScoutingAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  /** Milliseconds since 1970 (tests pass a fixed clock). */
  readonly now?: () => number;
}

export function ScoutingApp(props: ScoutingAppProps): JSX.Element {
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
  const { source } = setup;
  if (signedOut) {
    return <SignInPage page="scouting" wrongKey={locked === true} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PageHeader page={"scouting"} heading={null} />
        <PageTitle line="How the people in your league draft, and who they may take first.">
          Scouting
        </PageTitle>
        <LeagueBar
          setup={setup}
          onChange={setSetup}
          storage={storage}
          serverUrl={props.serverUrl}
          token={token}
          fetch={props.fetch}
          note="Scouting reads the league you choose here: its past drafts."
        />
        {source.kind === "typed" ? (
          <section class="ots-card osc-summary" data-plain="rule">
            <EmptyState>
              <p>
                Choose your league above (a Sleeper league link, or an ESPN league the extension
                read) and its leaguemates' draft habits show here.
                <GetExtension />
              </p>
            </EmptyState>
          </section>
        ) : (
          <Scout
            {...props}
            token={token}
            onKey={useKey}
            onLock={setLocked}
            platform={source.kind}
            leagueId={source.id}
          />
        )}
        <SiteFooter />
      </PlayerOpener>
    </div>
  );
}

interface PartProps extends ScoutingAppProps {
  readonly token: string;
  readonly onKey: (key: string) => void;
}

/** One league's report, read again when the league or key changes. */
function useScouting(
  props: PartProps,
  platform: Platform,
  leagueId: string,
  attempt: number,
): Scouted | null {
  const { fetch, serverUrl, token } = props;
  const [scouted, setScouted] = useState<Scouted | null>(null);
  useEffect(() => {
    let live = true;
    setScouted(null);
    void loadScouting(fetch, serverUrl, token, leagueId, undefined, platform).then((result) => {
      if (live) setScouted(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  return scouted;
}

/** The chosen league's report. A Sleeper one is made on request; an ESPN one is the
 * report the server kept from the extension's last read of the league page. */
function Scout(
  props: PartProps & {
    readonly platform: Platform;
    readonly leagueId: string;
    readonly onLock: (wrongKey: boolean) => void;
  },
) {
  const [attempt, setAttempt] = useState(0);
  const scouted = useScouting(props, props.platform, props.leagueId, attempt);
  return (
    <Body
      scouted={scouted}
      waiting={
        props.platform === "sleeper"
          ? "Reading the league's past drafts… the first look can take half a minute."
          : "Loading the report…"
      }
      onLock={props.onLock}
      onRetry={() => setAttempt((n) => n + 1)}
      now={props.now}
    />
  );
}

function Body(props: {
  readonly scouted: Scouted | null;
  readonly waiting: string;
  readonly onLock: (wrongKey: boolean) => void;
  readonly onRetry: () => void;
  readonly now?: (() => number) | undefined;
}): JSX.Element {
  const { scouted } = props;
  if (scouted === null) {
    return (
      <>
        <p class="ots-status" role="status">
          {props.waiting}
        </p>
        <div class="ots-skel osc-wait" aria-hidden="true">
          {Array.from({ length: 6 }, (_, i) => (
            <i key={i} />
          ))}
        </div>
      </>
    );
  }
  if (scouted.kind === "needs-key") {
    return <Locked wrongKey={scouted.wrongKey} onLock={props.onLock} />;
  }
  if (scouted.kind === "problem") {
    return (
      <Problem page what="the scouting report" message={scouted.message} onRetry={props.onRetry} />
    );
  }
  return <Report report={scouted.report} now={(props.now ?? Date.now)()} />;
}

/** "Read from ESPN 3 h ago" for a report the extension sent; "" for Sleeper. */
export function freshnessText(report: ScoutingReport, now: number): string {
  const age = ageText(report.readAt, now);
  if (age === "") return "";
  return `Sent by the extension from the ESPN league page (${age}). Open the league on ESPN again to refresh it.`;
}

export function seasonsText(report: ScoutingReport): string {
  const seasons = report.seasonsRead;
  if (seasons.length === 0) return "No past drafts of this league were found.";
  const noun = seasons.length === 1 ? "season" : "seasons";
  return `Read ${seasons.length} past ${noun} of this league (${seasons.join(", ")}).`;
}

export function Report(props: {
  readonly report: ScoutingReport;
  readonly now?: number;
}): JSX.Element {
  const { report } = props;
  const fresh = freshnessText(report, props.now ?? Date.now());
  return (
    <>
      <section class="ots-card osc-summary" data-plain="rule" aria-labelledby="osc-summary-title">
        <h2 id="osc-summary-title" class="osc-kicker">
          Before the draft
        </h2>
        <p class="osc-headline">{seasonsText(report)}</p>
        {fresh !== "" && <p class="otl-note">{fresh}</p>}
        <details class="osc-fold">
          <summary>How this is figured</summary>
          <p class="otl-note">{report.method}</p>
          {report.notes.length > 0 && (
            <ul class="osc-notes">
              {report.notes.map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          )}
        </details>
      </section>
      <FirstRound report={report} />
      <ul
        class="osc-grid"
        aria-label="Leaguemates"
        data-no-past={report.leaguemates.every((m) => m.seasons === 0) || undefined}
      >
        {report.leaguemates.map((mate) => (
          <li key={mate.managerId}>
            <Mate mate={mate} rounds={report.earlyRounds} teams={report.teams} />
          </li>
        ))}
      </ul>
    </>
  );
}

/** He, as the player view shows him from this page: only how often he went there. */
function tapped(player: LikelyPick): TapPlayer {
  return {
    ...player,
    team: player.nflTeam,
    facts: {
      tiles: [{ name: "Goes here", value: shareText(player.probability), under: "of test drafts" }],
      ways: [{ label: "See the tier list", href: "/app/board/" }],
    },
  };
}

/** Round 1 as a draft board: at each pick, who picks and the likeliest player. */
function FirstRound(props: { readonly report: ScoutingReport }): JSX.Element | null {
  const { report } = props;
  const spots = report.leaguemates
    .flatMap((mate) => mate.earlyPicks.map((pick) => ({ mate, pick, player: pick.likely[0] })))
    .filter((s) => s.pick.round === 1 && s.player !== undefined)
    .sort((a, b) => a.pick.pickNo - b.pick.pickNo);
  if (spots.length < 2) return null;
  return (
    <section class="osc-first" aria-labelledby="osc-first-title">
      <h2 id="osc-first-title">Round 1, likeliest player at each pick</h2>
      <ol style={{ "--across": spots.length % 6 === 0 ? 6 : spots.length % 4 === 0 ? 4 : 5 }}>
        {spots.map(
          ({ mate, pick, player }) =>
            player !== undefined && (
              <li key={pick.pickNo} class="ot-taps" style={{ "--team": teamWash(player.nflTeam) }}>
                <span class="osc-first-pick">
                  <b>{pickLabel(pick, report.teams)}</b> {mate.teamName}
                </span>
                <Tap
                  player={tapped(player)}
                  pic={<PlayerPic source="sleeper" player={{ ...player, team: player.nflTeam }} />}
                />
                <span class="osc-first-name">
                  {player.name}
                  <small>{shareText(player.probability)}</small>
                </span>
              </li>
            ),
        )}
      </ol>
    </section>
  );
}

/** How many of three dots a confidence fills. */
const DOTS: Readonly<Record<string, number>> = { none: 0, low: 1, medium: 2, high: 3 };

function Mate(props: {
  readonly mate: LeaguemateReport;
  readonly rounds: number;
  readonly teams: number;
}): JSX.Element {
  const { mate } = props;
  const title = `osc-mate-${mate.managerId}`;
  return (
    <article class="ots-card osc-mate" aria-labelledby={title}>
      <header class="osc-mate-head">
        {mate.teamSlot !== null && <span class="osc-slot">Pick {mate.teamSlot}</span>}
        <h2 id={title}>{mate.teamName}</h2>
      </header>
      <p class={`osc-confidence osc-${mate.confidence}`}>
        <span class={`osc-dots osc-dots-${DOTS[mate.confidence] ?? 0}`} aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
        {mate.confidenceText}
      </p>
      {mate.habits.length > 0 && (
        <ul class="osc-habits" aria-label={`${mate.teamName}: habits that repeat`}>
          {mate.habits.map((habit) => (
            <li key={habit.key}>{habit.text}</li>
          ))}
        </ul>
      )}
      {mate.seasons > 0 && mate.habits.length === 0 && (
        <p class="osc-quiet">Nothing stands out from the league in their past drafts.</p>
      )}
      {mate.noPattern.length > 0 && (
        <details class="osc-quiet osc-nopattern">
          <summary>
            <span class="osc-tag">No pattern</span> {mate.noPattern.length} habit
            {mate.noPattern.length === 1 ? "" : "s"} don't repeat
          </summary>
          {mate.noPattern.join(", ")}: these don't repeat from one season to the next, so they
          aren't shown.
        </details>
      )}
      {mate.earlyPicks.length > 0 && (
        <EarlyTable mate={mate} rounds={props.rounds} teams={props.teams} />
      )}
    </article>
  );
}

/** "1.03": round 1, its third pick. */
export function pickLabel(pick: EarlyPick, teams: number): string {
  if (teams <= 0) return `Pick ${pick.pickNo}`;
  const inRound = pick.pickNo - (pick.round - 1) * teams;
  return `${pick.round}.${String(inRound).padStart(2, "0")}`;
}

export function likelyText(player: LikelyPick): string {
  const where = [player.position, player.nflTeam].filter((p) => p !== null).join(", ");
  const name = where === "" ? player.name : `${player.name} (${where})`;
  return `${name} ${shareText(player.probability)}`;
}

function EarlyTable(props: {
  readonly mate: LeaguemateReport;
  readonly rounds: number;
  readonly teams: number;
}): JSX.Element {
  const { mate, rounds, teams } = props;
  return (
    <table class="otl-table osc-early">
      <caption>Likely picks, rounds 1-{rounds}</caption>
      <thead>
        <tr>
          <th scope="col">Pick</th>
          <th scope="col">Likeliest players (share of simulated drafts)</th>
        </tr>
      </thead>
      <tbody>
        {mate.earlyPicks.map((pick) => (
          <tr key={pick.pickNo}>
            <th scope="row">{pickLabel(pick, teams)}</th>
            <td>
              {pick.likely.length === 0 ? (
                "—"
              ) : (
                <div class="osc-likely">
                  {pick.likely.map((player) => (
                    <div key={player.name} class="osc-lp ot-taps" title={likelyText(player)}>
                      <Tap
                        player={tapped(player)}
                        pic={
                          <PlayerPic
                            source="sleeper"
                            player={{ ...player, team: player.nflTeam }}
                            size="s"
                          />
                        }
                      />
                      <span class="osc-lp-name">
                        {player.name}{" "}
                        <small>
                          {[player.position, player.nflTeam].filter((p) => p !== null).join(" · ")}
                        </small>
                      </span>
                      <span class="osc-lp-bar" aria-hidden="true">
                        <i style={{ width: `${Math.round(player.probability * 100)}%` }} />
                      </span>
                      <b>{shareText(player.probability)}</b>
                    </div>
                  ))}
                </div>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
