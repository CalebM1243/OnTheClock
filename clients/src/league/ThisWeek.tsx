/**
 * The "This week" tab: everything to do now on one screen, built from the two answers the
 * Lineup and Waivers tabs already read (this-week.ts). Each part shows as soon as it
 * arrives; if one fails the other still shows and the page says which is missing. Nothing
 * here is new advice, and each row opens the tab it came from.
 */
import { GoLink, type Go } from "./GoLink";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { LineupOut, WaiverAdvice } from "../core/api.gen";
import { BestLineupTable } from "./BestLineup";
import { howSureShort, howSureText, type Sureness } from "./HowSure";
import { MatchupCard } from "./MatchupCard";
import { RAIN_RETRY_MS, ReadAt } from "./Lineup";
import { loadLineup, type LoadedLineup } from "./lineup-load";
import { Loading } from "./Loading";
import { Freshness, useLiveRead, type Fresh, type LiveRead } from "./keep-current";
import { loadAdvice, loadChoice, loadEspnAdvice, type Failure, type Loaded } from "./load";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { Stale } from "./Stale";
import {
  changeCount,
  irJobs,
  LEAGUE_OVER,
  lineupJobs,
  nothingToDo,
  pickupJobs,
  type Job,
  type Pickups,
} from "./this-week";
import type { LeagueTab, TabProps } from "./types";
import { autoRefreshMs, lookAgainText, LockNote } from "./Waivers";

/** Both answers, each as it arrives (null while it is on the way), each kept current the
 * way the Lineup and Waivers tabs are: read again when the phone wakes and every few minutes. */
function useAnswers(props: TabProps, leagueId: string) {
  const { serverUrl, fetch, token, platform, storage, now } = props;
  const username = platform === "sleeper" ? (loadChoice(storage)?.username ?? null) : null;
  const key = [serverUrl, token, platform, leagueId, username ?? ""].join("\u0000");
  const lineup = useLiveRead<LoadedLineup>({
    key,
    read: () => loadLineup(fetch, serverUrl, token, platform, leagueId, username),
    now,
    replaces: (answer) => answer.kind !== "problem",
  });
  const advice = useLiveRead<Loaded>({
    key,
    read: (refresh) =>
      platform === "espn" || username === null
        ? loadEspnAdvice(fetch, serverUrl, token, leagueId)
        : loadAdvice(fetch, serverUrl, token, leagueId, username, undefined, refresh),
    now,
    pace: (shown) => (shown.kind === "ok" ? autoRefreshMs(shown.advice) : null),
  });
  useRainRetry(lineup);
  const again = (): void => {
    lineup.refresh();
    advice.refresh();
  };
  return { lineup, advice, again };
}

/** The rain forecast was still being read: ask once more, by itself, in a few seconds,
 * as the Lineup tab does, so a row here does not differ from its tab. */
function useRainRetry(read: LiveRead<LoadedLineup>): void {
  const { loaded, ask } = read;
  const pending = loaded?.kind === "ok" && loaded.lineup.rainPending;
  const [asked, setAsked] = useState(false);
  useEffect(() => {
    if (!pending || asked) return undefined;
    let live = true;
    const timer = setTimeout(() => {
      // "skipped": another read was under way; its answer carries the rain too.
      void ask().then((result) => {
        if (live && result !== "skipped") setAsked(true);
      });
    }, RAIN_RETRY_MS);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [pending, asked, ask, loaded]);
}

function JobRow(props: { readonly job: Job; readonly onOpen: (id: string) => void }): JSX.Element {
  const { job } = props;
  return (
    <li>
      <button type="button" class="otl-job" onClick={() => props.onOpen(job.from)}>
        {job.position !== null && (
          <span class="ot-pos" data-pos={job.position} aria-hidden="true">
            {job.position}
          </span>
        )}
        <span class="otl-job-main">
          <span class="otl-job-title">{job.title}</span>
          {job.detail !== null && (
            <span class="otl-job-detail">
              {job.detail}
              {job.status !== null && <span class="otl-job-status"> {job.status}</span>}
            </span>
          )}
          {job.by !== null && <span class="otl-job-by">{job.by}</span>}
        </span>
        {job.points !== null && (
          <span class="otl-job-right">
            <span class={`otl-job-pts${job.points.startsWith("+") ? " ot-up" : ""}`}>
              {job.points}
            </span>
            {job.span !== null && <span class="otl-job-span">{job.span}</span>}
          </span>
        )}
      </button>
    </li>
  );
}

/** A part still on the way, or one that could not be read: the other part still shows. */
function Missing(props: {
  readonly name: string;
  readonly loaded: Loaded | LoadedLineup | null;
  readonly onAgain: () => void;
}): JSX.Element | null {
  const { loaded } = props;
  if (loaded === null) return <Loading>{`Reading your ${props.name}…`}</Loading>;
  if (loaded.kind === "ok") return null;
  const why = loaded.kind === "problem" ? loaded.message : "";
  return (
    <div class="ots-status otl-missing">
      <p role="alert">{`The ${props.name} part is missing. ${why}`.trim()}</p>
      <button type="button" class="ot-btn" onClick={props.onAgain}>
        Try again
      </button>
    </div>
  );
}

/** One fold for how sure the advice is: closed, its line says it ("Lineup: tested.
 * Pickups: not proven."); open, the full sentences of the Lineup and Waivers tabs. */
export function Sure(props: {
  readonly lineup: LineupOut | null;
  readonly advice: WaiverAdvice | null;
  readonly platform: TabProps["platform"];
}): JSX.Element | null {
  const { lineup, advice } = props;
  const parts: { readonly name: string; readonly what: Sureness }[] = [
    ...(lineup !== null && lineup.best.length > 0
      ? [
          {
            name: "lineup",
            what: {
              tab: "lineup",
              platform: props.platform,
              guillotine: Boolean(lineup.survive),
              weeklySource: lineup.weeklySource,
            } as Sureness,
          },
        ]
      : []),
    ...(advice !== null
      ? [
          {
            name: "pickups",
            what: {
              tab: "waivers",
              lateBid: advice.moves.some((m) => typeof m.weeksLeft === "number"),
            } as Sureness,
          },
        ]
      : []),
  ];
  if (parts.length === 0) return null;
  const closed = parts
    .map((p) => `${p.name.charAt(0).toUpperCase()}${p.name.slice(1)}: ${howSureShort(p.what)}.`)
    .join(" ");
  return (
    <details class="otl-sure-fold">
      <summary>
        <strong>How sure are we?</strong> {closed}
      </summary>
      {parts.map((p) => (
        <p key={p.name} class="otl-sure">
          {howSureText(p.what).replace("How sure:", `How sure about your ${p.name}:`)}
        </p>
      ))}
    </details>
  );
}

/** A knocked-out team has no seats: its own line says why, not an empty list. */
function outLine(lineup: LineupOut): string {
  return lineup.noOdds ?? lineup.notes[0] ?? "Your team has no lineup to set this week.";
}

/** What replaces the whole tab: a key to enter, an old ESPN read, or a finished season. */
function blocked(
  lineup: LoadedLineup | null,
  advice: Loaded | null,
  onAgain: () => void,
): JSX.Element | null {
  const failed = [lineup, advice].filter((r) => r !== null && r.kind !== "ok") as Failure[];
  const key = failed.find((f) => f.kind === "needs-key");
  if (key?.kind === "needs-key") return <NeedsKey wrongKey={key.wrongKey} />;
  const stale = failed.find((f) => f.kind === "stale");
  if (stale?.kind === "stale")
    return (
      <Stale
        message={stale.message}
        onAgain={stale.over === true || stale.waiting === true ? undefined : onAgain}
      />
    );
  return null;
}

/** What goes with the pickup rows: the refresh reminder, the ones left out, the rest. */
function PickupNotes(props: {
  readonly picked: Pickups;
  readonly onOpen: (id: string) => void;
}): JSX.Element {
  const { picked } = props;
  return (
    <>
      {picked.pickups.length > 0 && (
        <p class="otl-note">Refresh after you make a pickup: your lineup may change.</p>
      )}
      {picked.leftOut > 0 && (
        <p class="otl-note">
          See Waivers for{" "}
          {picked.leftOut === 1 ? "one more pickup" : `${picked.leftOut} more pickups`}.
        </p>
      )}
      {picked.more > 0 && (
        <button type="button" class="ot-btn" onClick={() => props.onOpen("waivers")}>
          All pickups
        </button>
      )}
    </>
  );
}

/** The title of the jobs, and the reason a knocked-out team has nothing to do. */
function Head(props: {
  readonly week: number | undefined;
  readonly mine: LineupOut | null;
}): JSX.Element {
  const { mine } = props;
  return (
    <>
      <h2 id="otl-week-title">
        {props.week === undefined ? "This week" : `Do now, week ${props.week}`}
      </h2>
      {mine !== null && mine.best.length === 0 && <p class="otl-note">{outLine(mine)}</p>}
    </>
  );
}

/** The rows: lineup jobs, then pickups, with what goes with the pickups. */
function Rows(props: {
  readonly all: readonly Job[];
  readonly picked: Pickups | null;
  readonly go?: Go;
  readonly onOpen: (id: string) => void;
}): JSX.Element {
  return (
    <>
      {props.all.length > 0 && (
        <ul class="otl-jobs">
          {props.all.map((job) => (
            <JobRow key={job.key} job={job} onOpen={props.onOpen} />
          ))}
        </ul>
      )}
      {props.picked !== null && <PickupNotes picked={props.picked} onOpen={props.onOpen} />}
      {props.all.length > 0 && <GoLink go={props.go} what="lineup" />}
    </>
  );
}

/** The next time to look, and how sure each part is. */
function Foot(props: {
  readonly mine: LineupOut | null;
  readonly theirs: WaiverAdvice | null;
  readonly platform: TabProps["platform"];
}): JSX.Element {
  const { theirs } = props;
  const again = theirs?.lookAgain ?? null;
  const { mine } = props;
  return (
    <>
      {mine !== null && <ReadAt lineup={mine} platform={props.platform} />}
      {mine?.notes.map((note) => (
        <p key={note} class="otl-note">
          {note}
        </p>
      ))}
      {theirs !== null && <LockNote hold={theirs.lockHold} />}
      {theirs?.guillotine?.over === true && <p class="otl-note">{LEAGUE_OVER}</p>}
      {again !== null && <p class="otl-window">{lookAgainText(again)}</p>}
      <Sure lineup={props.mine} advice={theirs} platform={props.platform} />
    </>
  );
}

const weekOf = (mine: LineupOut | null, theirs: WaiverAdvice | null): number | undefined =>
  (mine ?? theirs)?.week;

/** What the two answers come to, so far. */
function workOut(lineup: LoadedLineup | null, advice: Loaded | null) {
  const mine = lineup?.kind === "ok" ? lineup.lineup : null;
  const theirs = advice?.kind === "ok" ? advice.advice : null;
  const jobs = mine === null ? [] : lineupJobs(mine, theirs);
  // A pickup is checked against the lineup changes, so it waits for the lineup's answer.
  const picked = theirs !== null && lineup !== null ? pickupJobs(theirs, mine) : null;
  return {
    mine,
    theirs,
    picked,
    changes: mine === null ? 0 : changeCount(mine),
    all: [...(theirs === null ? [] : irJobs(theirs)), ...jobs, ...(picked?.pickups ?? [])],
    week: weekOf(mine, theirs),
    waiting: theirs !== null && lineup === null,
  };
}

export function ThisWeekView(props: {
  readonly lineup: LoadedLineup | null;
  readonly advice: Loaded | null;
  readonly platform: TabProps["platform"];
  /** What to say when an answer on screen may be older than it looks (`Freshness`). */
  readonly notice?: JSX.Element;
  /** The league's id, for the link to where the changes are made. */
  readonly leagueId?: string;
  readonly onOpen: (id: string) => void;
  readonly onAgain: () => void;
}): JSX.Element {
  const { lineup, advice } = props;
  const go =
    props.leagueId === undefined
      ? undefined
      : { platform: props.platform, leagueId: props.leagueId };
  const instead = blocked(lineup, advice, props.onAgain);
  if (instead !== null) return instead;
  const w = workOut(lineup, advice);
  const best = w.mine !== null && w.mine.best.length > 0 ? w.mine : null;
  return (
    <div class="otl-weekpage" data-wide={best !== null}>
      <div class="otl-weekmain">
        {w.mine !== null && <MatchupCard lineup={w.mine} changes={w.changes} />}
        <section class="ots-card otl-week" aria-labelledby="otl-week-title">
          <Head week={w.week} mine={w.mine} />
          {props.notice}
          <Rows all={w.all} picked={w.picked} onOpen={props.onOpen} {...(go ? { go } : {})} />
          {w.waiting && <Loading>Checking pickups against your lineup…</Loading>}
          <Missing name="lineup" loaded={lineup} onAgain={props.onAgain} />
          <Missing name="waiver moves" loaded={advice} onAgain={props.onAgain} />
          {nothingToDo(w.mine, w.theirs, w.all.length) && (
            <p class="otl-week-nothing">Nothing to do right now.</p>
          )}
          <Foot mine={w.mine} theirs={w.theirs} platform={props.platform} />
        </section>
      </div>
      {best !== null && (
        <section class="ots-card otl-weekbest" aria-labelledby="otl-weekbest-title">
          <h2 id="otl-weekbest-title">Best lineup</h2>
          <BestLineupTable lineup={best} />
        </section>
      )}
    </div>
  );
}

function ThisWeekPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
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
  return <WeekLoaded {...props} leagueId={leagueId} />;
}

/** One "checking" line while either answer is being read again (with the older time), and a
 * failure notice for each answer that could not be had, since those name different things. */
function Notices(props: { readonly lineup: Fresh; readonly advice: Fresh }): JSX.Element {
  const { lineup, advice } = props;
  const times = [lineup.arrivedAt, advice.arrivedAt].filter((t): t is number => t !== null);
  const checking = {
    arrivedAt: times.length === 0 ? null : Math.min(...times),
    checking: lineup.checking || advice.checking,
    failed: false,
    refresh: lineup.refresh,
  };
  return (
    <>
      <Freshness read={checking} what="" />
      <Freshness
        read={{ ...lineup, checking: false, failed: lineup.failed && !lineup.checking }}
        what="a newer lineup"
      />
      <Freshness
        read={{ ...advice, checking: false, failed: advice.failed && !advice.checking }}
        what="newer moves"
      />
    </>
  );
}

function WeekLoaded(props: TabProps & { readonly leagueId: string }): JSX.Element {
  const { lineup, advice, again } = useAnswers(props, props.leagueId);
  return (
    <ThisWeekView
      lineup={lineup.loaded}
      advice={advice.loaded}
      notice={<Notices lineup={lineup} advice={advice} />}
      platform={props.platform}
      leagueId={props.leagueId}
      onOpen={props.onOpenTab ?? (() => undefined)}
      onAgain={again}
    />
  );
}

export const thisWeekTab: LeagueTab = {
  id: "week",
  label: "This week",
  panel: (props) => <ThisWeekPanel {...props} />,
};
