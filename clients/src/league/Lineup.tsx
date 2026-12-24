/**
 * The Lineup tab: the chance to beat this week's opponent, empty or injured starters,
 * the changes to make, a riskier or safer player when that really raises the chance,
 * close calls and the best lineup (docs/LINEUP.md). A guillotine league shows the chance to
 * survive the week instead, and every living team's risk. The odds are estimates from
 * projections, and nothing here ever changes a lineup on the platform.
 */
import { GoLink, type Go } from "./GoLink";
import type { JSX } from "preact";
import { createContext } from "preact";
import { useContext, useEffect, useRef, useState } from "preact/hooks";

import type {
  AutoSubOut,
  LineupHoleOut,
  LineupLiveOut,
  LineupOut,
  LineupPlayerOut,
  LineupSurviveOut,
  LineupSwapOut,
  WaiverAdvice,
} from "../core/api.gen";
import { BestLineupTable, range } from "./BestLineup";
import { MatchupCard } from "./MatchupCard";
import { Sure } from "./Sure";
import { Pic, PicturesFrom } from "./pics";
import { Counted, RainNote, shownPoints } from "./counted";
import { LINEUP_CSS } from "./lineup.styles";
import { DEFENDER_HOLE, DEFENDER_SLOTS } from "../core/idp";
import { coverTexts } from "./cover";
import { loadLineup, type LoadedLineup } from "./lineup-load";
import { WhatChanged, lineupItemHolds, useNews, whatChanged } from "./what-changed";
import { Freshness, useLiveRead } from "./keep-current";
import {
  ageText,
  canTryAgain,
  loadAdvice,
  loadChoice,
  loadEspnAdvice,
  weeklySourceText,
  type LeagueFetch,
  type Platform,
} from "./load";
import { NoLeague, useChosenLeague } from "./Moves";
import { PhoneAlerts } from "./PhoneAlerts";
import type { LeagueTab, TabProps } from "./types";
import { Loading } from "./Loading";
import { Stale } from "./Stale";
import { NeedsKey } from "./NeedsKey";

/** How long to wait before asking again when the rain forecast was still being read. */
export const RAIN_RETRY_MS = 4000;

export interface LineupProps {
  /** Show the small "Phone alerts" link in the heading (the card is below). */
  readonly alertsLink?: boolean;
  /** Called once the lineup has arrived or failed (the page below it waits for that). */
  readonly onSettled?: (() => void) | undefined;
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
  readonly now: () => number;
  /** Tests only: how long to wait before asking again for the rain forecast. */
  readonly rainRetryMs?: number;
  /** Opens another tab by its id (the Waivers tab, for a spot nobody can fill). */
  readonly onOpenTab?: ((id: string) => void) | undefined;
}

/** What a spot nobody on the bench can fill is told about the Waivers tab (issue #943). */
interface Pickups {
  /** The Waivers tab's own answer, once read; `null` while it loads or if it can't be read. */
  readonly advice: WaiverAdvice | null;
  /** "looking": the first request is out; "failed": the latest check was lost (not the same
   * as "nobody free"); "idle": nothing was asked, or it was answered. A later check while
   * an answer is held is quiet: it stays "idle" until it fails. */
  readonly status?: "idle" | "looking" | "failed";
  /** Asks again after a lost check; absent when a second try would only get the same answer. */
  readonly again?: (() => void) | undefined;
  readonly open?: (() => void) | undefined;
}
const PickupContext = createContext<Pickups>({ advice: null });

interface PickupState {
  /** What the answer is for: a new league starts from empty. */
  readonly key: string;
  readonly advice: WaiverAdvice | null;
  readonly status: "idle" | "looking" | "failed";
  readonly retry: boolean;
}

/** The league's Waivers answer, asked for only when a spot has nobody on the bench to fill
 * it, so every other visit costs nothing. */
function usePickups(props: LineupProps, loaded: LoadedLineup | null): Pickups {
  const { serverUrl, fetch, token, platform, leagueId, username } = props;
  const key = [serverUrl, token, platform, leagueId, username ?? ""].join("\u0000");
  const [state, setState] = useState<PickupState | null>(null);
  const [attempt, setAttempt] = useState(0);
  const stuck = loaded?.kind === "ok" && loaded.lineup.holes.some((hole) => hole.fix === null);
  useEffect(() => {
    if (!stuck || (platform === "sleeper" && username === null)) {
      setState(null);
      return undefined;
    }
    let live = true;
    // A held answer stays on screen while a later check is out: only a first look says so.
    setState((was) =>
      was?.key === key && was.advice !== null
        ? { ...was, status: "idle" }
        : { key, advice: null, status: "looking", retry: false },
    );
    const read =
      platform === "espn"
        ? loadEspnAdvice(fetch, serverUrl, token, leagueId)
        : loadAdvice(fetch, serverUrl, token, leagueId, username ?? "");
    void read.then((r) => {
      if (!live) return;
      // Any answer but a good one is a check that did not happen, not "nobody is free".
      setState((was) =>
        r.kind === "ok"
          ? { key, advice: r.advice, status: "idle", retry: false }
          : {
              key,
              advice: was?.key === key ? was.advice : null,
              status: "failed",
              retry: canTryAgain(r),
            },
      );
    });
    return () => {
      live = false;
    };
  }, [stuck, loaded, attempt, key, fetch, serverUrl, token, platform, leagueId, username]);
  const mine = state?.key === key ? state : null;
  return {
    advice: mine?.advice ?? null,
    status: mine?.status ?? (stuck ? "looking" : "idle"),
    again: mine?.status === "failed" && mine.retry ? () => setAttempt((n) => n + 1) : undefined,
  };
}

export function Lineup(props: LineupProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, username, now } = props;
  const read = useLiveRead<LoadedLineup>({
    key: [serverUrl, token, platform, leagueId, username ?? ""].join("\u0000"),
    read: () => loadLineup(fetch, serverUrl, token, platform, leagueId, username),
    now,
    // A "not in season" answer is a state (stale), not a lost read.
    replaces: (answer) => answer.kind !== "problem",
  });
  const { loaded, ask, refresh: again } = read;
  const news = useNews(
    loaded?.kind === "ok" ? loaded.lineup : null,
    read.arrivedAt,
    whatChanged,
    lineupItemHolds,
  );
  const pickups = usePickups(props, loaded);
  // The rain forecast was still being read: ask once more, by itself, in a few seconds.
  const [asked, setAsked] = useState(false);
  // Set as soon as the ask comes back, whatever the page has done since: the answer's own
  // re-render can clean the effect up before this callback runs, and a state set only
  // "while live" would then be lost, and the page would ask a third time (#1095).
  const askedOnce = useRef(false);
  const pending = loaded?.kind === "ok" && loaded.lineup.rainPending;
  useEffect(() => {
    if (!pending || asked || askedOnce.current) return undefined;
    const timer = setTimeout(() => {
      // Quietly: the lineup stays on the screen, and only a good answer replaces it.
      // "Asked" is set once the answer is in, so a slow answer isn't thrown away.
      void ask().then((result) => {
        // "skipped": another read was already under way; its answer carries the rain too.
        if (result === "skipped") return;
        askedOnce.current = true;
        setAsked(true);
      });
    }, props.rainRetryMs ?? RAIN_RETRY_MS);
    return () => clearTimeout(timer);
  }, [pending, asked, props.rainRetryMs, ask, loaded]);
  const settled = loaded !== null;
  useEffect(() => {
    if (settled) props.onSettled?.();
  }, [settled]);
  if (loaded === null) return <Loading onAgain={read.restart}>Working out your lineup…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale")
    return (
      <Stale
        message={loaded.message}
        onAgain={loaded.over === true || loaded.waiting === true ? undefined : again}
      />
    );
  if (loaded.kind !== "ok") {
    return (
      <div class="ots-status">
        <p class="otd-problem" role="alert">
          {loaded.message}
        </p>
        <button type="button" class="ot-btn" onClick={again}>
          Try again
        </button>
      </div>
    );
  }
  const { onOpenTab } = props;
  const open = onOpenTab === undefined ? undefined : (): void => onOpenTab("waivers");
  return (
    <PickupContext.Provider value={{ ...pickups, open }}>
      <LineupView
        lineup={loaded.lineup}
        platform={platform}
        now={now()}
        leagueId={leagueId}
        onRefresh={again}
        rainAsked={asked}
        {...(props.alertsLink === true ? { aside: <AlertsLink /> } : {})}
        notice={<Freshness read={read} what="a newer lineup" />}
        news={<WhatChanged news={news.news} now={now()} onDismiss={news.dismiss} />}
      />
    </PickupContext.Provider>
  );
}

/** "58%", never rounding a chance to a certain 0 or 100. */
export function chance(value: number): string {
  if (value > 0 && value < 0.01) return "under 1%";
  if (value < 1 && value > 0.99) return "over 99%";
  return `${Math.round(value * 100)}%`;
}

type Goal = "win" | "survival";

/** A change in the chance to win (or survive), in percentage points: "win chance +4%". */
export function chanceChange(value: number, goal: Goal = "win"): string {
  const percent = value * 100;
  if (Math.abs(percent) < 0.05) return `${goal} chance unchanged`;
  const digits = Math.abs(percent) < 1 ? 1 : 0;
  return `${goal} chance ${percent > 0 ? "+" : "−"}${Math.abs(percent).toFixed(digits)}%`;
}

function pointsChange(value: number): string {
  return `${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(1)} pts`;
}

function who(player: LineupPlayerOut): string {
  const about = [player.position, player.team].filter(Boolean).join(" · ");
  return about === "" ? player.name : `${player.name} (${about})`;
}

function Swap(props: {
  readonly swap: LineupSwapOut;
  readonly goal: Goal;
  readonly ranges?: boolean;
}): JSX.Element {
  const { swap, goal } = props;
  const line = (label: string, player: LineupPlayerOut): JSX.Element => (
    <p class="otl-line otl-swapline">
      <span class="otl-verb">{label}</span>{" "}
      <span>
        <Pic player={player} size={props.ranges === true ? "s" : "m"} />
        <strong>{who(player)}</strong>{" "}
        <span class="otl-proj">{shownPoints(player).toFixed(1)}</span>
        <Counted player={player} />
        {props.ranges === true && (
          <span class="otl-range">
            {range(player) === "final" ? "final" : `usually ${range(player)}`}
          </span>
        )}
      </span>
    </p>
  );
  return (
    <>
      {swap.start !== null && line("Start", swap.start)}
      {swap.sit !== null && line("Sit", swap.sit)}
      {swap.moves.map((move) => (
        <p key={move.player.playerId} class="otl-line otl-swapline">
          <span class="otl-verb">Move</span>{" "}
          <span>
            <Pic player={move.player} size="s" />
            {move.player.name} to {move.slot.replace("_", " ")}
          </span>
        </p>
      ))}
      <p class="otl-effect">
        {pointsChange(swap.pointsChange)}
        {swap.oddsChange !== null && ` · ${chanceChange(swap.oddsChange, goal)}`}
      </p>
    </>
  );
}

const FAR_AHEAD_MS = 6 * 24 * 60 * 60 * 1000;

/** "Sun 12:00 PM" in the reader's time zone, "" when unreadable. With `now`, a time more
 * than 6 days ahead names its date too ("Sun, Sep 12, 12:00 PM"): a bare weekday that far
 * off would read as the nearer one. */
export function dayAndTime(at: string, now?: number): string {
  const when = new Date(at);
  if (Number.isNaN(when.getTime())) return "";
  const time = when.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  if (now !== undefined && when.getTime() - now > FAR_AHEAD_MS) {
    const date = when.toLocaleDateString("en-US", {
      weekday: "short",
      month: "short",
      day: "numeric",
    });
    return `${date}, ${time}`;
  }
  const day = when.toLocaleDateString("en-US", { weekday: "short" });
  return `${day} ${time}`;
}

/** The first kickoff that locks one of these players, so the change must be made by then. */
export function deadline(players: readonly (LineupPlayerOut | null)[]): string | null {
  let first: string | null = null;
  for (const at of players.map((p) => p?.kickoff)) {
    if (typeof at !== "string" || dayAndTime(at) === "") continue;
    if (first === null || Date.parse(at) < Date.parse(first)) first = at;
  }
  return first;
}

function By(props: { readonly players: readonly (LineupPlayerOut | null)[] }): JSX.Element | null {
  const at = deadline(props.players);
  return at === null ? null : (
    <p class="otl-window">Do this before {dayAndTime(at, Date.now())}.</p>
  );
}

export function swapPlayers(swap: LineupSwapOut): (LineupPlayerOut | null)[] {
  return [swap.start, swap.sit, ...swap.moves.map((move) => move.player)];
}

/** Every player the tab shows, to see whether any is counted for less because of rain. */
export function shownPlayers(lineup: LineupOut): (LineupPlayerOut | null)[] {
  const swaps = [
    ...lineup.changes,
    ...lineup.closeCalls,
    ...(lineup.upside === null ? [] : [lineup.upside.swap]),
    ...lineup.holes.flatMap((hole) => (hole.fix === null ? [] : [hole.fix])),
  ];
  return [
    ...lineup.best.map((seat) => seat.player),
    ...lineup.holes.map((hole) => hole.player),
    ...swaps.flatMap(swapPlayers),
  ];
}

function HoleItem(props: {
  readonly hole: LineupHoleOut;
  readonly goal: Goal;
  /** What the Waivers tab lists for this spot, "" for none (see `coverTexts`). */
  readonly cover: string;
}): JSX.Element {
  const { hole, cover } = props;
  const pickups = useContext(PickupContext);
  const what =
    hole.player === null
      ? `${hole.slot} is empty`
      : `${hole.slot}: ${hole.player.name} (${hole.reason})`;
  const defender = DEFENDER_SLOTS.includes(hole.slot);
  return (
    <li class="otl-swap otl-hole">
      <p class="otl-line">
        {hole.player !== null && <Pic player={hole.player} />}
        <strong>{what}</strong>
      </p>
      {hole.fix === null && defender ? (
        <p class="otl-effect">{DEFENDER_HOLE}</p>
      ) : hole.fix === null ? (
        <>
          <p class="otl-effect">
            No one on your bench to start there.{cover !== "" && ` ${cover}`}
            {pickups.status === "looking" && " Looking for a free player…"}
            {pickups.status === "failed" &&
              (cover !== ""
                ? " Couldn't check again, so he may be gone."
                : " Couldn't check for free players.")}
          </p>
          {pickups.again !== undefined && (
            <button type="button" class="ot-btn" onClick={pickups.again}>
              Try again
            </button>
          )}
          {pickups.open !== undefined && (
            <button type="button" class="ot-btn" data-wrap="true" onClick={pickups.open}>
              See the pickup on Waivers
            </button>
          )}
        </>
      ) : (
        <>
          <Swap swap={{ ...hole.fix, sit: null }} goal={props.goal} />
          <By players={[hole.player, ...swapPlayers(hole.fix)]} />
        </>
      )}
    </li>
  );
}

/** "You trail by 24.0 with 1 of your players left." */
export function standingText(live: LineupLiveOut): string | null {
  if (live.opponentPoints === null) return null;
  const margin = live.points - live.opponentPoints;
  const left = `${live.left} of your players left`;
  if (live.unscored || live.ended) return null; // the scores of some games aren't in, so no margin
  if (Math.abs(margin) < 0.05) return `You're level with ${left}.`;
  return `You ${margin < 0 ? "trail" : "lead"} by ${Math.abs(margin).toFixed(1)} with ${left}.`;
}

/** What the odds leave out when the ESPN read is older than some games. */
function oddsScope(live: LineupLiveOut | null | undefined): string {
  if (!live) return "";
  if (live.unscored) return "The odds leave out games that began after ESPN was read.";
  return live.ended ? "The odds are as of ESPN's last read (some games have ended since)." : "";
}

function Scoreboard(props: { readonly live: LineupLiveOut }): JSX.Element {
  const { live } = props;
  const read = live.asOf === null ? "" : dayAndTime(live.asOf);
  return (
    <>
      {live.ended && !live.unscored && (
        <p class="otl-note">
          Games have ended since ESPN was read{read === "" ? "" : ` (${read})`}, so their final
          scores aren't counted. Open the league on ESPN on your computer to see them.
        </p>
      )}
      {live.unscored && (
        <p class="otl-note">
          Games have started since ESPN was read{read === "" ? "" : ` (${read})`}, so their scores
          aren't counted. Open the league on ESPN on your computer to see them.
        </p>
      )}
      {live.known && (
        <p class="otl-score">
          {live.unscored || live.ended
            ? `So far, as of ${read === "" ? "ESPN's last read" : read} `
            : "So far "}
          <strong>{live.points.toFixed(1)}</strong>
          {live.opponentPoints !== null && (
            <>
              {" "}
              to <strong>{live.opponentPoints.toFixed(1)}</strong>
            </>
          )}
        </p>
      )}
      <p class="otl-note">
        Players still to finish: {live.left} of yours
        {live.opponentLeft !== null && `, ${live.opponentLeft} of theirs`}.
      </p>
      {live.rough && (
        <p class="otl-note">Games are in progress, so these odds are rough. Refresh to update.</p>
      )}
    </>
  );
}

/** ESPN's lineup is only as new as the extension's last read; `projectionsAt` is its time.
 * Without the set lineup (an old extension), no lineup was read to speak of. */
export function ReadAt(props: {
  readonly lineup: LineupOut;
  readonly platform: Platform | undefined;
}): JSX.Element | null {
  const { startersKnown, projectionsAt } = props.lineup;
  if (props.platform !== "espn" || !startersKnown || !projectionsAt) return null;
  const read = dayAndTime(projectionsAt);
  if (read === "") return null;
  return (
    <p class="otl-note">
      Your ESPN lineup as read {read}. Changed it since? Open the league on ESPN on your computer.
    </p>
  );
}

function AgeLine(props: { readonly age: string; readonly onRefresh: () => void }): JSX.Element {
  return (
    <p class="otl-age">
      {props.age !== "" && <span>Projections {props.age}</span>}
      <button type="button" class="otl-refresh" onClick={props.onRefresh}>
        Refresh
      </button>
    </p>
  );
}

/** What the matchup says beyond its bar: a gap in their lineup, or why there are no odds. */
function MatchupNotes(props: {
  readonly lineup: LineupOut;
  readonly todo: boolean;
}): JSX.Element | null {
  const { lineup, todo } = props;
  const { survive } = lineup;
  if (survive) return <SurvivalNotes lineup={lineup} survive={survive} todo={todo} />;
  if (lineup.oddsSet !== null && lineup.oddsBest !== null) {
    return lineup.oddsIfTheyFix === null ? null : (
      <p class="otl-note">
        Their lineup has a gap. If they fill it, your chance with{" "}
        {todo ? "these changes" : "the best lineup below"} is {chance(lineup.oddsIfTheyFix)}.
      </p>
    );
  }
  return (
    <>
      <p>{lineup.noOdds}</p>
      {lineup.best.length > 0 && (
        <p class="otl-note">Your lineup as set projects {lineup.pointsSet.toFixed(1)}.</p>
      )}
    </>
  );
}

/** The matchup first, with the age of the projections and what games have begun to say. */
function Matchup(props: {
  readonly aside: JSX.Element | null;
  readonly lineup: LineupOut;
  readonly now: number;
  readonly onRefresh: () => void;
}): JSX.Element {
  const { lineup } = props;
  const todo = lineup.holes.length + lineup.changes.length > 0;
  const changes = lineup.changes.length + lineup.holes.filter((hole) => hole.fix !== null).length;
  return (
    <MatchupCard
      lineup={lineup}
      changes={changes}
      title={`Week ${lineup.week} lineup`}
      hideScore
      aside={props.aside}
      scope={oddsScope(lineup.live)}
    >
      <MatchupNotes lineup={lineup} todo={todo} />
      {lineup.live && <Scoreboard live={lineup.live} />}
      <AgeLine age={ageText(lineup.projectionsAt, props.now)} onRefresh={props.onRefresh} />
    </MatchupCard>
  );
}

/** Where the numbers come from, and what to know before relying on them. */
function Notes(props: {
  readonly lineup: LineupOut;
  readonly platform?: Platform;
  readonly rainAsked?: boolean;
}): JSX.Element {
  const { lineup } = props;
  const sourceLine = weeklySourceText(lineup.weeklySource);
  return (
    <div class="otl-notes">
      <ReadAt lineup={lineup} platform={props.platform} />
      {lineup.notes.map((note) => (
        <p key={note} class="otl-note">
          {note}
        </p>
      ))}
      <RainNote players={shownPlayers(lineup)} />
      {lineup.rainPending && (
        <p class="otl-note">
          {props.rainAsked === true
            ? "The rain forecast isn't in yet, so this lineup leaves it out. Reload in a minute."
            : "Still reading the rain forecast. This page will update."}
        </p>
      )}
      {sourceLine !== "" && <p class="otl-note">{sourceLine}</p>}
    </div>
  );
}

function goalOf(lineup: LineupOut): Goal {
  return lineup.survive ? "survival" : "win";
}

function SurvivalNotes(props: {
  readonly lineup: LineupOut;
  readonly survive: LineupSurviveOut;
  readonly todo: boolean;
}): JSX.Element {
  const { lineup, survive, todo } = props;
  if (survive.teamsLeft < 2) return <p>You're the last team standing.</p>;
  return (
    <>
      {survive.chanceIfTheyFix !== null && (
        <p class="otl-note">
          Some teams have gaps in their lineups. If they fill them, your chance with{" "}
          {todo ? "these changes" : "the best lineup below"} is {chance(survive.chanceIfTheyFix)}.
        </p>
      )}
      <p class="otl-note">
        No opponent: the lowest of {survive.teamsLeft} scores is out. Your lineup as set projects{" "}
        {lineup.pointsSet.toFixed(1)}.
      </p>
    </>
  );
}

function AtRisk(props: { readonly survive: LineupSurviveOut }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otl-lineup-risk">
      <h2 id="otl-lineup-risk">Who could go out</h2>
      <p class="otl-note">
        Each team's chance of the lowest score this week, with lineups as set now.
      </p>
      <table class="otl-table">
        <thead>
          <tr>
            <th scope="col">Team</th>
            <th scope="col">Chance out</th>
          </tr>
        </thead>
        <tbody>
          {props.survive.teams.map((team, i) => (
            <tr key={`${team.team}-${i}`} class={team.mine ? "otl-mine" : undefined}>
              <td>
                {team.team}
                {team.mine && " (you)"}
              </td>
              <td class="num">{chance(team.chanceOut)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function ToDo(props: { readonly lineup: LineupOut; readonly go?: Go }): JSX.Element {
  const { holes, changes, startersKnown } = props.lineup;
  const goal = goalOf(props.lineup);
  const covers = coverTexts(holes, useContext(PickupContext).advice);
  return (
    <>
      {holes.length > 0 && (
        <section
          class={goal === "survival" ? "ots-card otl-danger" : "ots-card"}
          data-tone={goal === "survival" ? "danger" : undefined}
          aria-labelledby="otl-lineup-holes"
        >
          <h2 id="otl-lineup-holes" tabIndex={-1}>
            Fix first
          </h2>
          {goal === "survival" && (
            <p class="otl-warning">A starter who can't score can end your season.</p>
          )}
          <ul class="otl-swaps">
            {holes.map((hole, i) => (
              <HoleItem key={`${hole.slot}-${i}`} hole={hole} goal={goal} cover={covers[i] ?? ""} />
            ))}
          </ul>
        </section>
      )}
      {changes.length > 0 && (
        <section class="ots-card" aria-labelledby="otl-lineup-changes">
          <h2 id="otl-lineup-changes" tabIndex={-1}>
            Changes to make
          </h2>
          {changes.length > 1 && changes.some((swap) => swap.moves.length > 0) && (
            <p class="otl-note">
              Each change is worked out on its own. The lineup below shows where everyone ends up.
            </p>
          )}
          <ul class="otl-swaps">
            {changes.map((swap) => (
              <li key={`${swap.start?.playerId}-${swap.sit?.playerId}`} class="otl-swap">
                <Swap swap={swap} goal={goal} />
                <By players={swapPlayers(swap)} />
              </li>
            ))}
          </ul>
          <GoLink go={props.go} what="lineup" />
        </section>
      )}
      {holes.length > 0 && changes.length === 0 && <GoLink go={props.go} what="lineup" />}
      <AutoSubs lineup={props.lineup} />
      {startersKnown && holes.length === 0 && changes.length === 0 && (
        <p class="ots-card">
          {props.lineup.fine
            ? "Your lineup is fine. Changing it would add too few points to matter; see Close calls."
            : "Your set lineup already has the most projected points."}
        </p>
      )}
    </>
  );
}

/** Sleeper leagues with auto-subs on: whom to name for a Questionable starter. The server
 * leaves the list out when there is no one to name, so it may be missing. */
function AutoSubs(props: { readonly lineup: LineupOut }): JSX.Element | null {
  const pairs: readonly AutoSubOut[] | undefined = props.lineup.autoSubs;
  if (pairs === undefined || pairs.length === 0) return null;
  const first = deadline(pairs.map((pair) => ({ ...pair.starter, kickoff: pair.before })));
  return (
    <section class="ots-card" aria-labelledby="otl-lineup-subs">
      <h2 id="otl-lineup-subs">Auto-subs</h2>
      <ul class="otl-swaps">
        {pairs.map((pair) => (
          <li key={`${pair.starter.playerId}-${pair.sub.playerId}`} class="otl-swap">
            <p class="otl-line">
              <Pic player={pair.sub} size="s" />
              Name <strong>{pair.sub.name}</strong> for <strong>{pair.starter.name}</strong>{" "}
              (Questionable). If he's ruled out, {pair.sub.name} goes in by himself.
            </p>
          </li>
        ))}
      </ul>
      <p class="otl-window">
        Set this in Sleeper's phone app{first === null ? "" : ` before ${dayAndTime(first)}`}. We
        can't see which subs you've already named.
      </p>
    </section>
  );
}

/** No riskier pick. With a lineup called fine, the best one isn't the set one, so no
 * claim that it is also the best chance. */
function NoRisk(props: { readonly fine: boolean; readonly goal: Goal }): JSX.Element {
  const aim = props.goal === "survival" ? "survive" : "win";
  return (
    <p class="ots-card">
      No riskier pick helps this week
      {!props.fine && `: the best projected lineup is also your best chance to ${aim}`}.
    </p>
  );
}

function Risk(props: { readonly lineup: LineupOut }): JSX.Element | null {
  const { upside, oddsBest, survive } = props.lineup;
  const board = props.lineup.live ?? null;
  const standing = board === null ? null : standingText(board);
  const goal = goalOf(props.lineup);
  const alone = survive ? survive.teamsLeft < 2 : false;
  if ((!survive && oddsBest === null) || alone) return null;
  if (upside === null) return <NoRisk fine={props.lineup.fine} goal={goal} />;
  return (
    <section class="ots-card" aria-labelledby="otl-lineup-upside">
      <h2 id="otl-lineup-upside">
        {upside.kind === "safer" ? "Play it safer" : "Take more upside"}
      </h2>
      <p>
        {goal === "survival"
          ? upside.kind === "safer"
            ? "The steadier player makes the lowest score less likely."
            : "The player with the bigger range makes the lowest score less likely."
          : standing !== null
            ? `${standing} The ${upside.kind === "safer" ? "steadier player" : "player with the bigger range"} wins more often from here.`
            : upside.kind === "safer"
              ? "You're ahead on projection, so the steadier player wins more often."
              : "You're behind on projection, so the player with the bigger range wins more often."}
      </p>
      <div class="otl-swap">
        <Swap swap={upside.swap} goal={goal} ranges />
      </div>
    </section>
  );
}

export function LineupView(props: {
  readonly lineup: LineupOut;
  readonly platform?: Platform;
  /** The league's id, for the link to where the change is made. */
  readonly leagueId?: string;
  readonly now: number;
  readonly onRefresh: () => void;
  /** The page has already asked once more for the rain forecast. */
  readonly rainAsked?: boolean;
  readonly notice?: JSX.Element | null;
  /** The line saying what is new since the last read (`WhatChanged`). */
  readonly news?: JSX.Element | null;
  /** Small, at the right end of the matchup's heading. */
  readonly aside?: JSX.Element | null;
}): JSX.Element {
  const { lineup } = props;
  const go =
    props.platform === undefined || props.leagueId === undefined
      ? undefined
      : { platform: props.platform, leagueId: props.leagueId };
  const out = lineup.best.length === 0;
  return (
    <div class="otl-lineup" data-wide={!out}>
      {props.notice}
      <div class="otl-lineup-left">
        <Matchup
          lineup={lineup}
          now={props.now}
          onRefresh={props.onRefresh}
          aside={props.aside ?? null}
        />
        {/* No seats: a knocked-out team, with nothing to set. The matchup says why. */}
        {!out && <ToDo lineup={lineup} {...(go ? { go } : {})} />}
        <Sure lineup={lineup} lateBid={null} platform={props.platform} card />
      </div>
      {!out && (
        <div class="otl-lineup-right">
          <BestLineup lineup={lineup} />
          <Lower lineup={lineup} />
        </div>
      )}
      <Notes
        lineup={lineup}
        {...(props.platform ? { platform: props.platform } : {})}
        {...(props.rainAsked === undefined ? {} : { rainAsked: props.rainAsked })}
      />
      {props.news}
    </div>
  );
}

/** A link to the Phone alerts card below, small enough to sit in the matchup's heading. */
function AlertsLink(): JSX.Element {
  return (
    <button
      type="button"
      class="otl-alertlink"
      onClick={() => {
        const title = document.getElementById("otl-alerts-title");
        title?.scrollIntoView({ block: "start" });
        title?.focus();
      }}
    >
      Phone alerts
    </button>
  );
}

function BestLineup(props: { readonly lineup: LineupOut }): JSX.Element {
  return (
    <section class="ots-card otl-best" aria-labelledby="otl-lineup-best">
      <h2 id="otl-lineup-best" tabIndex={-1}>
        Best lineup
      </h2>
      <BestLineupTable lineup={props.lineup} />
      <p class="otl-note">
        Odds and ranges are estimates from this week's projections and how far real scores have
        landed from them. A range covers 8 weeks in 10. Once a game starts its players are locked
        and their scores count; refresh for the newest. Handcuff never changes your lineup: make
        changes on your league's site.
      </p>
    </section>
  );
}

/** Below the best lineup: the near misses, the riskier pick, and who could go out. */
function Lower(props: { readonly lineup: LineupOut }): JSX.Element {
  const { lineup } = props;
  const { survive } = lineup;
  return (
    <>
      {lineup.closeCalls.length > 0 && (
        <section class="ots-card" aria-labelledby="otl-lineup-close">
          <h2 id="otl-lineup-close">Close calls</h2>
          <p class="otl-note">
            {lineup.closeCalls.some((swap) => swap.pointsChange >= 0.05)
              ? "Swaps that would add very little, or cost you the least."
              : "The swaps into the best lineup that would cost you the least."}
          </p>
          <ul class="otl-swaps">
            {lineup.closeCalls.map((swap) => (
              <li key={`${swap.start?.playerId}-${swap.sit?.playerId}`} class="otl-swap">
                <Swap swap={swap} goal={goalOf(lineup)} ranges />
              </li>
            ))}
          </ul>
        </section>
      )}
      <Risk lineup={lineup} />
      {survive && survive.teamsLeft > 1 && <AtRisk survive={survive} />}
    </>
  );
}

function LineupPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  // The alerts card is drawn once the lineup has arrived (or failed): before that it would
  // be the only thing on the page, and jump down when the lineup comes (#1204).
  const [lineupIn, setLineupIn] = useState(false);
  if (typeof leagueId !== "string") {
    return (
      <NoLeague
        leagueId={leagueId}
        platform={props.platform}
        storage={props.storage}
        token={props.token}
      />
    );
  }
  const { serverUrl, fetch, token, platform, storage, now, push } = props;
  const username = platform === "sleeper" ? (loadChoice(storage)?.username ?? null) : null;
  return (
    <div class="otl-lineup">
      <Lineup
        serverUrl={serverUrl}
        fetch={fetch}
        token={token}
        platform={platform}
        leagueId={leagueId}
        username={username}
        now={now}
        onOpenTab={props.onOpenTab}
        onSettled={() => setLineupIn(true)}
        {...(push ? { alertsLink: true } : {})}
      />
      {push && lineupIn && (
        <PhoneAlerts
          serverUrl={serverUrl}
          fetch={fetch}
          token={token}
          browser={push}
          platform={platform}
          leagueId={leagueId}
          username={username}
        />
      )}
    </div>
  );
}

export const lineupTab: LeagueTab = {
  id: "lineup",
  label: "Lineup",
  panel: (props) => (
    <PicturesFrom platform={props.platform}>
      <LineupPanel {...props} />
    </PicturesFrom>
  ),
  css: LINEUP_CSS,
};
