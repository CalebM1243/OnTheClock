/**
 * The "This week" tab: everything to do now on one screen, built from the two answers the
 * Lineup and Waivers tabs already read (this-week.ts). Each part shows as soon as it
 * arrives; if one fails the other still shows and the page says which is missing. Nothing
 * here is new advice, and each row opens the tab it came from.
 */
import { Problem, ProblemRow } from "../site/Problem";
import { GoLink, type Go } from "./GoLink";
import { KeepOnPhone } from "./KeepOnPhone";
import { rememberKind } from "./kind";
import { ClaimsLine } from "./ClaimsLine";
import type { ComponentChildren, JSX } from "preact";
import { useContext, useEffect, useRef, useState } from "preact/hooks";

import type { LineupOut, WaiverAdvice } from "../core/api.gen";
import { PicturesFrom } from "./pics";
import { BriefRow } from "./BriefRow";
import { MoveRow } from "./move-row";
import { AroundLeague } from "./AroundLeague";
import { BadgeJobs } from "./badge-jobs";
import { KeptFold } from "./KeptLine";
import { MatchupCard, ScoresNote } from "./MatchupCard";
import { sideNumbers, type Stage, stageOf } from "./matchup-words";
import { PreviewLink } from "./PreviewLink";
import { useWatchRow } from "./WatchRow";
import { NewsLineLater } from "./NewsLineLater";
import { Icon } from "../site/Icon";
import type { LastWeek } from "./last-week";
import { GoalLine } from "./GoalCards";
import { useGoals } from "./use-goals";
import { lastShown, useLastWeek } from "./news-day";
import { WithBoth } from "./WithBoth";
import { JustNowLater } from "./JustNowLater";
import { RAIN_RETRY_MS, ReadAt, scoresMissing } from "./lineup-words";
import { LineupGains } from "./gain";
import { livePaceMs } from "./live-pace";
import { loadLineup, type LoadedLineup } from "./lineup-load";
import { keptAdvice, keptLineup } from "./kept";
import { keptLineupLine } from "./stale-lineup";
import { Loading } from "./Loading";
import { Freshness, Since, useLiveRead, type Fresh, type LiveRead } from "./keep-current";
import { isOld } from "./age";
import {
  chosenLeague,
  ageText,
  loadAdvice,
  loadEspnAdvice,
  type Failure,
  type Loaded,
} from "./load";
import { ChanceContext } from "./chance-seen";
import { COUNTS_ITSELF } from "./best-ball";
import { pickupListed } from "./cover";
import type { Asking } from "./find-player";
import { hasStillFree } from "./still-free";
import { FixRow } from "./fix-row";
import { BYE_HEADING, onBye } from "./playoff-week";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { AFTER, goUnder, OverRosterCard } from "./OverRosterCard";
import { Sure } from "./Sure";
import { About } from "../site/About";
import { Stale } from "./Stale";
import { Starters } from "./Starters";
import { WeekSideLater } from "./WeekSideLater";
import { outOf } from "./guillotine-week";
import { KnockedOut } from "./KnockedOut";
import {
  LEAGUE_OVER,
  lineupFirst,
  nothingToDo,
  oneDefense,
  withoutDone,
  workOut,
  type Job,
  type Pickups,
  type Work,
} from "./this-week";
import {
  AllMarked,
  DoneButton,
  DoneLines,
  markedJob,
  isMarked,
  MarkedLeague,
  MarkNote,
  MarksContext,
} from "./marked";
import { useShort, useTwoColumns } from "./two-columns";
import type { LeagueTab, TabProps } from "./types";
import { useSlide } from "../ui/motion";
import { WIDE_FROM } from "../site/wide";
import { CalmMark } from "./calm";
import { autoRefreshMs, lookAgainText, LockNote } from "./waiver-words";

/** Both answers, each as it arrives (null while it is on the way), each kept current the
 * way the Lineup and Waivers tabs are: read again when the phone wakes and every few minutes. */
export function useAnswers(props: TabProps, leagueId: string) {
  const { serverUrl, fetch, token, platform, storage, now } = props;
  const username = chosenLeague(storage, platform)?.username ?? null;
  const key = [serverUrl, token, platform, leagueId, username ?? ""].join("\u0000");
  const whose = { storage, token, platform, leagueId, username };
  const lineup = useLiveRead<LoadedLineup>({
    key,
    read: () => loadLineup(fetch, serverUrl, token, platform, leagueId, username),
    now,
    replaces: (answer) => answer.kind !== "problem" || answer.gone === true,
    pace: (shown) => (shown.kind === "ok" ? livePaceMs(shown.lineup, platform, now()) : null),
    kept: keptLineup(whose),
  });
  const advice = useLiveRead<Loaded>({
    key,
    read: (refresh) =>
      platform === "espn" || username === null
        ? loadEspnAdvice(fetch, serverUrl, token, leagueId)
        : loadAdvice(fetch, serverUrl, token, leagueId, username, undefined, refresh),
    now,
    pace: (shown) => (shown.kind === "ok" ? autoRefreshMs(shown.advice) : null),
    kept: keptAdvice(whose),
  });
  useRainRetry(lineup);
  // The waiver answer says the league's kind: the More list then opens with the right rows.
  useKnownKind(storage, platform, advice.loaded);
  const again = (): void => {
    lineup.refresh();
    advice.refresh();
  };
  return { lineup, advice, again };
}

function useKnownKind(
  storage: TabProps["storage"],
  platform: TabProps["platform"],
  advice: Loaded | null,
): void {
  const guillotine = advice?.kind === "ok" ? Boolean(advice.advice.guillotine) : null;
  useEffect(() => {
    if (guillotine !== null) rememberKind(storage, platform, guillotine);
  }, [guillotine, platform]);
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

/** The row in one sentence, for a screen reader's button. */
function jobLabel(job: Job): string {
  const sides = [job.first, job.second].flatMap((side) => [side?.text, side?.player?.injury]);
  const fills = job.fills === undefined ? null : `fills your ${job.fills} spot`;
  return [...sides, fills, job.points, job.span].filter(Boolean).join(", ");
}

/** A lineup change or a pickup; the whole row opens the tab it came from. */
function JobRow(props: {
  readonly job: Job;
  readonly short: boolean;
  readonly onOpen: (id: string) => void;
  readonly free: FreeLook;
}): JSX.Element {
  const { job } = props;
  return (
    <li data-row data-instead={job.instead}>
      {/* The row opens its tab, each picture its player and each tag its sentence: buttons
          side by side, the row's own stretched under the others. */}
      <div class="otl-job">
        <button
          type="button"
          class="otl-job-go"
          aria-label={jobLabel(job)}
          onClick={() => props.onOpen(job.from)}
        />
        {job.bare === undefined ? (
          <Shown job={job} short={props.short} />
        ) : (
          <FixRow
            hole={job.bare.hole}
            goal={job.bare.goal}
            words={job.notes.join(" ")}
            asking={job.bare.look ? props.free.asking : undefined}
            advice={props.free.advice}
            onMore={() => props.onOpen("waivers")}
          />
        )}
        <DoneButton
          mark={job.mark}
          what={job.first.text}
          claim={job.claim === true}
          runs={job.runs}
        />
      </div>
    </li>
  );
}

/** Where a bare spot's row looks for a free player, and the waiver answer beside it. */
interface FreeLook {
  readonly asking: Asking | undefined;
  readonly advice: WaiverAdvice | null;
}
const NO_LOOK: FreeLook = { asking: undefined, advice: null };

function freeLook(w: Work, asking: Asking | undefined): FreeLook {
  if (asking === undefined || !hasStillFree(w.theirs, asking.platform)) return NO_LOOK;
  return { asking, advice: w.theirs };
}

const hasBare = (w: Work): boolean => w.jobs.some((job) => job.bare?.look === true);

function Shown(props: { readonly job: Job; readonly short: boolean }): JSX.Element {
  return props.short ? <BriefRow move={props.job} /> : <MoveRow move={props.job} alone />;
}

/** Grey shapes of what is coming, about its size, so the page does not jump when it lands. */
function Shapes(props: { readonly rows: number }): JSX.Element {
  return (
    <div class="otl-shapes" aria-hidden="true">
      {Array.from({ length: props.rows }, (_, i) => (
        <div key={i} class="otl-shape-row">
          <i class="otl-shape-face" />
          <i class="otl-shape-words" />
          <i class="otl-shape-num" />
        </div>
      ))}
    </div>
  );
}

/** Nothing has arrived yet: the same shapes the page opened with (site/first-screen.tsx), so
 * nothing moves between the two, and the sentence below. */
function FirstLoad(props: { readonly onAgain: () => void }): JSX.Element {
  return (
    <Loading shape="tab" onAgain={props.onAgain}>
      Reading your lineup and waiver moves…
    </Loading>
  );
}

/** A part still on the way, or one that could not be read: the other part still shows. */
function Missing(props: {
  readonly name: string;
  readonly loaded: Loaded | LoadedLineup | null;
  readonly onAgain: () => void;
}): JSX.Element | null {
  const { loaded } = props;
  if (loaded === null) {
    return (
      <>
        <Shapes rows={2} />
        <Loading shape="none">{`Reading your ${props.name}…`}</Loading>
      </>
    );
  }
  if (loaded.kind === "ok") return null;
  const part = props.name.charAt(0).toUpperCase() + props.name.slice(1);
  const message = "message" in loaded ? loaded.message : undefined;
  return <ProblemRow part={part} message={message} onRetry={props.onAgain} />;
}

/** A knocked-out team has no seats: its own line says why, not an empty list. */
function outLine(lineup: LineupOut): string {
  return lineup.noOdds ?? lineup.notes[0] ?? "Your team has no lineup to set this week.";
}

/** Whether the waiver moves, here before the lineup, wait for it. Drawn alone they stand
 * where the score card then lands, and it pushes them down a third of a phone's screen. The
 * shapes the page opened with stay instead, so nothing moves when the lineup is in. An answer
 * that is no moves (a key to enter, an old read) or that says the team is out is shown at
 * once: neither waits for a score. */
export function waitsForLineup(advice: Loaded): boolean {
  return advice.kind === "ok" && outOf(advice.advice.guillotine ?? null) === null;
}

/** What replaces the whole tab: a key to enter, an old ESPN read, or a finished season. */
function blocked(
  lineup: LoadedLineup | null,
  advice: Loaded | null,
  onAgain: () => void,
  leagueId: string | undefined,
): JSX.Element | null {
  if (lineup === null && (advice === null || waitsForLineup(advice)))
    return <FirstLoad onAgain={onAgain} />;
  const failed = [lineup, advice].filter((r) => r !== null && r.kind !== "ok") as Failure[];
  const key = failed.find((f) => f.kind === "needs-key");
  if (key?.kind === "needs-key") return <NeedsKey wrongKey={key.wrongKey} />;
  const stale = failed.find((f) => f.kind === "stale");
  if (stale?.kind === "stale")
    return (
      <Stale
        message={stale.message}
        leagueId={leagueId}
        over={stale.over}
        onAgain={stale.over === true || stale.waiting === true ? undefined : onAgain}
      />
    );
  return bothFailed(lineup, advice, onAgain);
}

/** Both reads failed: one block, whose button asks for both again. */
function bothFailed(
  lineup: LoadedLineup | null,
  advice: Loaded | null,
  onAgain: () => void,
): JSX.Element | null {
  if (lineup?.kind !== "problem" || advice?.kind !== "problem") return null;
  return <Problem page what="this week" message={lineup.message} onRetry={onAgain} />;
}

/** What goes with the pickup rows: the refresh reminder, the ones left out, the rest. */
function PickupNotes(props: {
  readonly picked: Pickups;
  readonly onOpen: (id: string) => void;
}): JSX.Element {
  const { picked } = props;
  return (
    <>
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

/** On a bye there is nothing that has to be done, so the list is not called "Do now". */
function weekTitle(week: number | undefined, mine: LineupOut | null): string {
  if (week === undefined) return "This week";
  return onBye(mine) ? `Week ${week}` : `Do now, week ${week}`;
}

/** Under the card of a team over the limit, the rest waits. */
function headTitle(w: Work): string {
  if (!w.over) return weekTitle(w.week, w.mine);
  return w.count > 0 ? AFTER : `Week ${w.week ?? ""}`.trim();
}

/** Both answers are in and the drop is all there is to do: no list for a heading. */
const onlyTheDrop = (w: Work): boolean =>
  w.over !== null && w.count === 0 && w.mine !== null && w.theirs !== null;

/** The title of the jobs, and the reason a knocked-out team has nothing to do. */
function Head(props: {
  readonly w: Work;
  /** Kept for screen readers and focus, out of sight. */
  readonly hidden: boolean;
}): JSX.Element {
  const { mine } = props.w;
  return (
    <>
      <h2 id="otl-week-title" class={props.hidden ? "ot-sr" : undefined} data-page-heading>
        {headTitle(props.w)}
      </h2>
      {mine !== null && mine.best.length === 0 && <p class="otl-note">{outLine(mine)}</p>}
    </>
  );
}

/** The rows under one small heading, left out when it is the only group. */
function Group(props: {
  readonly name: string | null;
  readonly jobs: readonly Job[];
  readonly onOpen: (id: string) => void;
  readonly free?: FreeLook;
}): JSX.Element {
  const short = useShort();
  return (
    <>
      {props.name !== null && <h3 class="otl-group">{props.name}</h3>}
      <ul class="otl-jobs">
        {props.jobs.map((job) => (
          <JobRow
            key={job.key}
            job={job}
            short={short}
            onOpen={props.onOpen}
            free={props.free ?? NO_LOOK}
          />
        ))}
      </ul>
    </>
  );
}

/** The rows under their names, in the order they are shown. */
function groupsOf(w: Work, beside: boolean, now: number) {
  const pickups = beside ? [] : (w.picked?.pickups ?? []);
  const ir = { name: "Injured reserve", jobs: beside ? [] : w.ir };
  const lineup = { name: onBye(w.mine) ? BYE_HEADING : "Your lineup", jobs: w.jobs };
  const top = lineupFirst(ir.jobs, w.jobs, now) ? [lineup, ir] : [ir, lineup];
  return [...top, { name: "Pickups", jobs: pickups }].filter((group) => group.jobs.length > 0);
}

/** Who must leave injured reserve, the lineup jobs, then the pickups, each under its name.
 * The first group needs none; a lineup change due before the IR move goes above it. With the
 * pickups in a card of their own, who must leave injured reserve goes there too: nobody can
 * be added before. */
function Rows(props: {
  readonly w: Work;
  readonly now: number;
  /** The pickups stand in a card of their own beside this one. */
  readonly beside: boolean;
  readonly go?: Go;
  readonly onOpen: (id: string) => void;
  readonly asking: Asking | undefined;
}): JSX.Element {
  const { w, beside, onOpen } = props;
  const groups = groupsOf(w, beside, props.now);
  const marked = w.done.map((job) => markedJob(job.mark ?? job.key, job.first));
  const changes = w.todo;
  return (
    <>
      {groups.map((group) => (
        <Group
          key={group.name}
          // The players to take out of IR need no name while they stand first.
          name={
            (groups.length > 1 || group.name === BYE_HEADING) &&
            !(group === groups[0] && group.jobs === w.ir)
              ? group.name
              : null
          }
          jobs={group.jobs}
          onOpen={onOpen}
          free={freeLook(w, props.asking)}
        />
      ))}
      {(w.jobs.length > 0 || changes > 0) && (
        <GoLink
          go={props.go}
          changes={changes}
          others={beside && (w.picked?.pickups.length ?? 0) > 0}
        />
      )}
      {w.picked !== null && !beside && <PickupNotes picked={w.picked} onOpen={onOpen} />}
      {w.count === 0 && marked.length > 0 && nothingToDo(w.mine, w.theirs, 0) && (
        <AllMarked count={marked.length} />
      )}
      <DoneLines jobs={marked} />
    </>
  );
}

/** On a wide screen, the pickups beside the lineup moves; shapes until they are in. */
function PickupsCard(props: {
  readonly ir: Work["ir"];
  readonly picked: Pickups | null;
  readonly onOpen: (id: string) => void;
  readonly onAgain: () => void;
}): JSX.Element {
  const { picked, onOpen } = props;
  return (
    <section class="ots-card otl-week" aria-labelledby="otl-pickups-title">
      <h2 id="otl-pickups-title">Pickups</h2>
      {picked === null ? (
        <Missing name="waiver moves" loaded={null} onAgain={props.onAgain} />
      ) : (
        <>
          <Group name={null} jobs={[...props.ir, ...picked.pickups]} onOpen={onOpen} />
          <PickupNotes picked={picked} onOpen={onOpen} />
        </>
      )}
    </section>
  );
}

/** How the server's note on where the numbers come from starts (`AVERAGED_NOTE` in
 * api/lineup.py): nothing to act on, so it stands in the fold. */
const AVERAGED_START = "This week: average of ";

/** The next time to look, what to know first, and the fold that explains the rest. */
function Foot(props: {
  readonly mine: LineupOut | null;
  readonly theirs: WaiverAdvice | null;
  readonly platform: TabProps["platform"];
  readonly now: number;
  readonly read: Fresh | undefined;
  /** A pickup is listed above. */
  readonly pickups: boolean;
  /** Every job of the week, those marked done too. */
  readonly jobs: readonly Job[];
  /** There is nothing to do, so the card says so. */
  readonly quiet?: boolean;
  /** A row above already says whom to drop while drops are locked. */
  readonly lockSaid?: boolean;
}): JSX.Element {
  const { mine, theirs } = props;
  // A quiet best ball week says this in the card above, in place of the tick's line.
  const said = props.quiet === true && mine?.bestBall === true ? COUNTS_ITSELF : null;
  const again = theirs?.lookAgain ?? null;
  return (
    <div class="otl-foot">
      {again !== null && <p class="otl-window">{lookAgainText(again)}</p>}
      {mine?.notes
        .filter((note) => !note.startsWith(AVERAGED_START) && note !== said)
        .map((note) => (
          <p key={note} class="otl-note">
            {note}
          </p>
        ))}
      {theirs !== null && props.lockSaid !== true && (
        <LockNote hold={theirs.lockHold} platform={props.platform} />
      )}
      {theirs?.guillotine?.over === true && <p class="otl-note">{LEAGUE_OVER}</p>}
      <AboutWeek {...props} />
    </div>
  );
}

/** How old the numbers are, how sure we are, and the rest that explains the tab. */
function AboutWeek(props: Parameters<typeof Foot>[0]): JSX.Element {
  const { mine, theirs } = props;
  const lateBid =
    theirs === null || theirs.addsOff === true
      ? null
      : theirs.moves.some((move) => typeof move.weeksLeft === "number");
  return (
    <About
      state={
        <Since
          read={props.read}
          at={(mine ?? theirs)?.projectionsAt ?? null}
          now={props.now}
          visit={props.platform === "espn" ? (mine ?? theirs)?.projectionsAt : null}
        />
      }
    >
      <ScoresNote lineup={mine} />
      {mine?.notes
        .filter((note) => note.startsWith(AVERAGED_START))
        .map((note) => (
          <p key={note}>{note}</p>
        ))}
      <Sure lineup={mine} lateBid={lateBid} platform={props.platform} />
      {mine !== null && <ReadAt lineup={mine} platform={props.platform} />}
      {theirs?.lookAgain && <p>Late news often changes this: look again then.</p>}
      {props.pickups && <p>Refresh after you make a pickup: your lineup may change.</p>}
      <MarkNote jobs={props.jobs} />
    </About>
  );
}

const adviceIn = (loaded: Loaded | null): WaiverAdvice | null =>
  loaded?.kind === "ok" ? loaded.advice : null;

/** What stands in the whole tab's place, if anything. */
function insteadOfWeek(props: Parameters<typeof goneCard>[0] & { readonly leagueId?: string }) {
  const stale = blocked(props.lineup, props.advice, props.onAgain, props.leagueId);
  return stale ?? goneCard(props);
}

/** A knocked-out team's whole tab: one card, under any notice about the answers' age. */
function goneCard(props: {
  readonly lineup: LoadedLineup | null;
  readonly advice: Loaded | null;
  readonly notice?: JSX.Element;
  readonly onOpen: (id: string) => void;
  readonly onAgain: () => void;
}): JSX.Element | null {
  const { lineup, advice } = props;
  const theirs = advice?.kind === "ok" ? (advice.advice.guillotine ?? null) : null;
  const mine = lineup?.kind === "ok" ? (lineup.lineup.knockedOut ?? null) : null;
  const league = outOf(theirs);
  if (league === null && (mine === null || theirs?.over === true)) return null;
  return (
    <div class="otl-weekpage">
      {props.notice !== undefined && <div class="otl-weeknotice">{props.notice}</div>}
      <KnockedOut
        week={league === null ? (mine?.week ?? null) : league.outWeek}
        league={league}
        onOpen={props.onOpen}
        missing={<Missing name="league" loaded={advice} onAgain={props.onAgain} />}
      />
    </div>
  );
}

/** How last week ended, until the next one starts: a tap opens that week's recap. While it
 * is being read its place is held by words nobody sees, so the page under it stays put. */
function LastWeekRow(props: {
  readonly last: LastWeek | null | undefined;
  readonly coming: boolean;
  readonly guillotine: boolean;
  readonly onOpen: (id: string) => void;
}): JSX.Element | null {
  const waited = useRef(false);
  if (!props.last) {
    if (!props.coming) return null;
    waited.current = true;
    return (
      <div class="otl-lastweek" data-wait aria-hidden="true">
        <span>
          {props.guillotine
            ? "Week 11: you got through, 111.1 points. Out: Team name, 11.1."
            : "Week 11: you won 111.1 to 111.1"}
        </span>
        <Icon name="chevron-right" />
      </div>
    );
  }
  return (
    <button
      type="button"
      class="otl-lastweek"
      data-late={waited.current}
      onClick={() => props.onOpen("week-recap")}
    >
      <span>{props.last.long}</span>
      <Icon name="chevron-right" />
    </button>
  );
}

/** Whether there is nothing to do, as of an answer that is not the last visit's. */
const isQuiet = (w: Work, kept: boolean | undefined): boolean =>
  kept !== true && w.done.length === 0 && nothingToDo(w.mine, w.theirs, w.count);

type ViewProps = Parameters<typeof ThisWeekView>[0] & { readonly w: Work };

function WeekFoot(props: ViewProps): JSX.Element {
  const { w } = props;
  return (
    <Foot
      mine={w.mine}
      theirs={w.theirs}
      platform={props.platform}
      now={props.now}
      read={props.read}
      pickups={w.adds}
      jobs={[...w.ir, ...w.jobs, ...(w.picked?.pickups ?? []), ...w.done]}
      quiet={isQuiet(w, props.kept)}
      lockSaid={
        w.theirs?.lockHold === "open" &&
        hasBare(w) &&
        freeLook(w, props.asking).asking !== undefined
      }
    />
  );
}

/** Under the starters, the foot of a week with nothing to do. */
function Underfoot(props: ViewProps): JSX.Element | null {
  if (!isQuiet(props.w, props.kept)) return null;
  return (
    <div class="otl-underfoot">
      <WeekFoot {...props} />
    </div>
  );
}

/** The league's other scores, once the lineup brings some. */
function Others(props: {
  readonly lineup: LineupOut | null;
  readonly now: number;
  /** As the row of score cards under the starters, not the list under the jobs. */
  readonly short: boolean;
  readonly here: boolean;
}): JSX.Element | null {
  const { lineup } = props;
  if (!props.here || !lineup?.around) return null;
  const { around, teamId } = lineup;
  return <AroundLeague around={around} mine={teamId} now={props.now} short={props.short} />;
}

/** What there is to do. With nothing, and starters to show, it is one flat row, so their
 * points are on the first screen; the foot then stands under them. */
function Jobs(
  props: ViewProps & {
    readonly go: Go | undefined;
    readonly withStarters: boolean;
    readonly beside: boolean;
    /** One column: the league's scores stand after the starters, not here. */
    readonly short: boolean;
  },
): JSX.Element {
  const { w, go, lineup, advice } = props;
  const nothing = isQuiet(w, props.kept);
  const flat = nothing && props.withStarters;
  return (
    <div class="otl-weekmain">
      {/* Under the match card with nothing to do, else under what there is to do, so the
          first of it stays on a phone's first screen. */}
      {nothing && props.watch}
      <section
        class={flat ? "ots-card otl-week otl-flat" : "ots-card otl-week"}
        aria-labelledby="otl-week-title"
      >
        <Head w={w} hidden={flat || onlyTheDrop(w)} />
        <Rows
          w={w}
          now={props.now}
          beside={props.beside}
          onOpen={props.onOpen}
          asking={props.asking}
          {...goUnder(w.over, go)}
        />
        <Missing name="lineup" loaded={lineup} onAgain={props.onAgain} />
        {!(props.beside && advice === null) && (
          <Missing name="waiver moves" loaded={advice} onAgain={props.onAgain} />
        )}
        {nothing && (
          <div class="otl-calm">
            <CalmMark />
            {w.mine?.bestBall === true ? (
              <p>{COUNTS_ITSELF}</p>
            ) : (
              <p class="otl-week-nothing">Nothing to do right now.</p>
            )}
          </div>
        )}
        {!flat && <WeekFoot {...props} />}
      </section>
      {!nothing && advice !== null && props.watch}
      <Others lineup={w.mine} now={props.now} short={false} here={!props.short} />
    </div>
  );
}

/** Whether the pickups go beside the lineup moves on a wide screen: when there are both. While
 * the pickups are on their way their place is kept and the starters under it wait, so nothing
 * on the screen moves when they land. */
function pickupsBeside(w: Work, waits: boolean): boolean {
  return (
    w.jobs.length > 0 && (waits || (w.picked !== null && w.ir.length + w.picked.pickups.length > 0))
  );
}

/** Beside what there is to do: the pickups, when they go there, then the starters. */
function Side(
  props: ViewProps & { readonly best: LineupOut; readonly beside: boolean },
): JSX.Element | null {
  const { w, best, beside, onOpen } = props;
  // Before the first kickoff the faces say nothing the lineup jobs over them don't: in one
  // column they wait for the scores, or for a week with no lineup job.
  const short = useShort();
  const spare = short && w.jobs.length > 0 && stageOf(best) === "before";
  if (spare) return null;
  return (
    <div class="otl-weekside">
      {beside && (
        <PickupsCard ir={w.ir} picked={w.picked} onOpen={onOpen} onAgain={props.onAgain} />
      )}
      {!(beside && props.advice === null) && (
        <Starters
          lineup={best}
          kept={props.kept === true}
          rows={!short}
          onOpen={() => onOpen("lineup")}
        />
      )}
      <KeptFold lineup={best} />
      {!short && props.later}
    </div>
  );
}

/** The page around its cards. A job that is done goes, and everything under it moves up. */
function Page(props: {
  readonly w: Work;
  /** Both answers are in: until then rows come, and nothing is done. */
  readonly settled: boolean;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { w } = props;
  const jobs = [...w.ir, ...w.jobs, ...(w.picked?.pickups ?? [])].map((job) => job.key).join();
  const page = useSlide<HTMLDivElement>(props.settled ? jobs : null, true);
  return (
    <div ref={page} class="otl-weekpage" data-wide={w.mine !== null && w.mine.best.length > 0}>
      {props.children}
    </div>
  );
}

/** How old the projections are, once that is worth knowing. */
function oldProjections(at: LineupOut["projectionsAt"], now: number): JSX.Element | null {
  if (!isOld(at, now)) return null;
  return <span class="otl-note">Projections {ageText(at, now)}</span>;
}

/** The league the links to where the changes are made lead to. */
function whereToGo(props: {
  readonly platform: TabProps["platform"];
  readonly leagueId?: string;
}): { platform: TabProps["platform"]; leagueId: string } | undefined {
  return props.leagueId === undefined
    ? undefined
    : { platform: props.platform, leagueId: props.leagueId };
}

/** One line over the jobs when a message of today reached no phone. It comes with the
 * lineup's answer, so nothing moves when it shows. */
function MissedAlert(props: { readonly lineup: LineupOut | null; readonly now: number }) {
  const at = props.lineup?.missedAlertAt;
  if (typeof at !== "number") return null;
  if (new Date(at * 1000).toDateString() !== new Date(props.now).toDateString()) return null;
  return (
    <p class="otl-note otl-missed">
      An alert didn't reach your phone. <a href="/app/account/#alert-messages">Read it.</a>
    </p>
  );
}

/** The preview is for a week with an opponent; a survival week has none. */
function gamePreview(mine: LineupOut, preview: JSX.Element | null | undefined) {
  return mine.opponent !== null && !mine.survive ? preview : null;
}

/** The news line, where no card under the starters says the news. */
function newsUnder(
  short: boolean,
  { news, later }: { readonly news?: JSX.Element | null; readonly later?: JSX.Element | null },
): JSX.Element | null | undefined {
  return short || (later ?? null) === null ? news : null;
}

export function ThisWeekView(props: {
  readonly lineup: LoadedLineup | null;
  readonly advice: Loaded | null;
  readonly platform: TabProps["platform"];
  /** What to say when an answer on screen may be older than it looks (`Freshness`). */
  readonly notice?: JSX.Element;
  /** How last week ended, while that is news. */
  readonly last?: LastWeek | null;
  /** It is still being read, and there is likely to be a row. */
  readonly lastComing?: boolean;
  /** The two live reads as one. */
  readonly read?: Fresh;
  /** Part of it is the last visit's: "nothing to do" was true then, so it isn't said. */
  readonly kept?: boolean;
  /** The lineup, with its odds, is the last visit's. */
  readonly oldOdds?: boolean;
  /** The league's id, for the link to where the changes are made. */
  readonly leagueId?: string;
  /** The row under the starters (KeepOnPhone.tsx). */
  readonly keep?: JSX.Element | null;
  /** The line about your players' news, at the end. */
  readonly news?: JSX.Element | null;
  /** With two columns, the cards under the starters (WeekSide.tsx); they say the news. */
  readonly later?: JSX.Element | null;
  /** "Just now", under the score while games are on. */
  readonly justNow?: JSX.Element | null;
  readonly onOpen: (id: string) => void;
  readonly onAgain: () => void;
  readonly now: number;
  /** The way to "Your Sunday", on a day with games (WatchRow.tsx). */
  readonly watch?: JSX.Element | null;
  /** The way to the matchup's preview, on its card. */
  readonly preview?: JSX.Element | null;
  /** Who is asking, for the line naming who is free and still plays (StillFree.tsx). */
  readonly asking?: Asking;
}): JSX.Element {
  const { lineup, advice } = props;
  const go = whereToGo(props);
  const wide = useTwoColumns(WIDE_FROM);
  const marks = useContext(MarksContext);
  const short = useShort();
  const instead = insteadOfWeek(props);
  if (instead !== null) return instead;
  const all = workOut(lineup, advice, props.platform);
  const w = oneDefense(marks === null ? all : withoutDone(all, (job) => isMarked(marks, job)));
  const best = w.mine !== null && w.mine.best.length > 0 ? w.mine : null;
  const beside = wide && best !== null && pickupsBeside(w, advice === null);
  return (
    <Page w={w} settled={lineup !== null && advice !== null}>
      {/* Over everything: the scores are as old as the jobs under them. */}
      {props.notice !== undefined && <div class="otl-weeknotice">{props.notice}</div>}
      <OverRosterCard over={w.over} go={go} />
      <LastWeekRow
        last={props.last}
        coming={props.lastComing === true}
        guillotine={Boolean(w.theirs?.guillotine)}
        onOpen={props.onOpen}
      />
      {w.mine !== null && (
        <MatchupCard
          lineup={w.mine}
          changes={w.changes}
          kept={props.kept === true}
          old={props.oldOdds === true}
          pickup={pickupListed(w.mine, w.theirs)}
          scope={short ? "" : scoresMissing(w.mine.live)}
          aside={oldProjections(w.mine.projectionsAt, props.now)}
          site={props.platform}
        >
          {gamePreview(w.mine, props.preview)}
        </MatchupCard>
      )}
      {props.justNow}
      <MissedAlert lineup={w.mine} now={props.now} />
      <ClaimsLine results={adviceIn(advice)?.claims} now={props.now} />
      <Jobs {...props} {...{ w, go, beside, short }} withStarters={best !== null} />
      {best !== null && <Side {...props} w={w} best={best} beside={beside} />}
      <Others lineup={w.mine} now={props.now} short here={short} />
      {best !== null && <Underfoot {...props} w={w} />}
      {newsUnder(short, props)}
      {props.keep}
    </Page>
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

/** Both reads as one: "checking" while either is on its way, as old as the older one. */
function together(lineup: Fresh, advice: Fresh): Fresh {
  const times = [lineup.arrivedAt, advice.arrivedAt].filter((t): t is number => t !== null);
  return {
    arrivedAt: times.length === 0 ? null : Math.min(...times),
    checking: lineup.checking || advice.checking,
    again: lineup.again === true && advice.again === true,
    failed: false,
    refresh: lineup.refresh,
    kept: lineup.kept === true || advice.kept === true,
    // A failed read has its own line below.
    openedKept: !lineup.failed && !advice.failed && (lineup.openedKept || advice.openedKept),
  };
}

/** One "checking" line while either answer is being read again, and a failure notice for
 * each answer that could not be had, since those name different things. */
function Notices(props: { readonly lineup: Fresh; readonly advice: Fresh }): JSX.Element {
  const { lineup, advice } = props;
  // The line about the kept lineup says why for both: one cause, one notice and one button.
  const sameWhy = lineup.why !== undefined && lineup.why === advice.why;
  const oneCause = lineup.failed && (lineup.kept === true || (advice.failed && sameWhy));
  return (
    <>
      <Freshness read={together(lineup, advice)} what="" />
      <Freshness
        read={{
          ...lineup,
          openedKept: false,
          checking: false,
          failed: lineup.failed && !lineup.checking,
          refresh: () => {
            lineup.refresh();
            if (oneCause && advice.failed) advice.refresh();
          },
        }}
        what="a newer lineup"
        keptText={keptLineupLine}
      />
      {!oneCause && (
        <Freshness
          read={{
            ...advice,
            openedKept: false,
            checking: false,
            failed: advice.failed && !advice.checking,
          }}
          what="newer moves"
        />
      )}
    </>
  );
}

/** Offered once this week's answer is in, so the person has seen what they would keep. */
function keepCard(
  props: TabProps,
  leagueId: string,
  answers: readonly ({ readonly kind: string } | null)[],
): JSX.Element | null {
  const { install, storage, platform, token } = props;
  if (install === undefined || !answers.some((answer) => answer?.kind === "ok")) return null;
  return (
    <KeepOnPhone
      install={install}
      storage={storage}
      platform={platform}
      leagueId={leagueId}
      username={chosenLeague(storage, platform)?.username ?? null}
      withKey={token !== ""}
      now={props.now()}
    />
  );
}

/** The line about your players' news, once both answers are in. An injury that a job
 * above already says is not counted again. */
function inJobsOf(
  platform: TabProps["platform"],
  lineup: LoadedLineup | null,
  advice: Loaded | null,
): ReadonlySet<string> {
  const w = workOut(lineup, advice, platform);
  const jobs = [...w.ir, ...w.jobs, ...(w.picked?.pickups ?? [])];
  return new Set(
    jobs.flatMap((job) => [job.first, job.second]).flatMap((side) => side?.player?.name ?? []),
  );
}

/** Your starters as they are set; without `setSeats` that is the best lineup. */
const startersOf = (lineup: LineupOut): readonly string[] =>
  lineup.startersKnown
    ? (lineup.setSeats ?? lineup.best).flatMap(({ player }) => player?.playerId ?? [])
    : [];

function newsLine(
  props: TabProps & { readonly leagueId: string },
  username: string | null,
  lineup: LoadedLineup | null,
  advice: Loaded | null,
): JSX.Element {
  const { serverUrl, fetch, token, platform, storage, leagueId, now } = props;
  const inJobs = inJobsOf(platform, lineup, advice);
  const starters = lineup?.kind === "ok" ? startersOf(lineup.lineup) : [];
  return (
    <NewsLineLater
      {...{ serverUrl, fetch, token, platform, leagueId, username, storage, inJobs, now }}
      starters={starters}
      ready={platform !== "yahoo" && lineup?.kind === "ok" && advice !== null}
    />
  );
}

/** The cards under the starters on a wide page (WeekSide.tsx), once both answers are in. */
function laterCards(
  props: TabProps & { readonly leagueId: string },
  username: string | null,
  lineup: LoadedLineup | null,
  advice: Loaded | null,
): JSX.Element | null {
  const { serverUrl, fetch, token, platform, storage, leagueId, now } = props;
  if (platform === "yahoo" || lineup?.kind !== "ok" || advice === null) return null;
  const { week, survive } = lineup.lineup;
  return (
    <WeekSideLater
      {...{ serverUrl, fetch, token, platform, storage, leagueId, username, now, week }}
      survival={Boolean(survive || adviceIn(advice)?.guillotine)}
      inJobs={inJobsOf(platform, lineup, advice)}
      onOpen={props.onOpenTab ?? (() => undefined)}
    />
  );
}

const gamesOver = (mine: LineupOut | null): boolean =>
  mine !== null && (stageOf(mine) === "final" || mine.live?.ended === true);

/** A starter's game has begun, by the games' own state and never by his points. */
const gamesBegun = (mine: LineupOut): boolean =>
  stageOf(mine) !== "before" || mine.best.some((seat) => seat.player?.locked === true);

/** The card's two numbers, `null` where it has none. */
function cardNumbers(mine: LineupOut, stage: Stage): { mine: number; theirs: number } | null {
  const sides = sideNumbers(mine, stage);
  const [a, b] = [sides.mine.points, sides.theirs.points];
  return a === null || b === null ? null : { mine: a, theirs: b };
}

/** The card's link to the preview; Yahoo leagues have none. */
function previewLink(
  props: TabProps,
  leagueId: string,
  mine: LineupOut | null,
  kept: boolean | undefined,
): JSX.Element | null {
  if (props.platform === "yahoo") return null;
  const page = sameGame(mine, kept);
  return <PreviewLink {...props} leagueId={leagueId} page={page} over={gamesOver(mine)} />;
}

/** The card's own numbers for the preview of the same game. */
function sameGame(mine: LineupOut | null, kept: boolean | undefined) {
  if (kept === true || mine?.teamId === undefined || mine.opponentId === undefined)
    return undefined;
  const started = gamesBegun(mine);
  return {
    week: mine.week,
    started,
    totals: started ? null : cardNumbers(mine, "before"),
    score: started ? cardNumbers(mine, stageOf(mine)) : null,
    mineTeam: Number(mine.teamId),
    theirTeam: Number(mine.opponentId),
    chance: mine.oddsSet,
    others: (mine.around?.games ?? []).filter(
      (game) => ![game.first.teamId, game.second.teamId].includes(mine.teamId ?? ""),
    ),
  };
}

function WeekLoaded(props: TabProps & { readonly leagueId: string }): JSX.Element {
  const { lineup, advice, again } = useAnswers(props, props.leagueId);
  const { serverUrl, fetch, token, platform, storage, leagueId } = props;
  const username = chosenLeague(storage, platform)?.username ?? null;
  const goals = useGoals(props, `${platform}:${leagueId}`);
  const watch = useWatchRow(props);
  const mine = lineup.loaded?.kind === "ok" ? lineup.loaded.lineup : null;
  const last = useLastWeek(
    { serverUrl, fetch, token, platform, leagueId, username: username ?? "" },
    lineup.loaded !== null && advice.loaded !== null,
    props.now,
  );
  return (
    <ChanceContext.Provider
      value={{ storage, platform, leagueId, username, read: { fetch, serverUrl, token } }}
    >
      <WithBoth
        {...{ serverUrl, fetch, token, platform, leagueId, username }}
        lineup={mine}
        read={lineup}
        pickup={pickupListed(mine, adviceIn(advice.loaded))}
        tab="This week"
        onOpenTab={props.onOpenTab}
      >
        <MarkedLeague
          {...{ storage, token, platform, leagueId }}
          lineup={mine}
          advice={advice.loaded?.kind === "ok" ? advice.loaded.advice : null}
          now={props.now()}
        >
          <BadgeJobs
            {...{ storage, platform, leagueId }}
            lineup={lineup.loaded}
            advice={advice.loaded}
            kept={lineup.kept === true || advice.kept === true}
            now={props.now}
          />
          <LineupGains lineup={mine} current={lineup.kept !== true}>
            <ThisWeekView
              lineup={lineup.loaded}
              advice={advice.loaded}
              {...lastShown(last, props.now(), mine?.week)}
              notice={<Notices lineup={lineup} advice={advice} />}
              read={together(lineup, advice)}
              kept={lineup.kept === true || advice.kept === true}
              oldOdds={lineup.kept === true}
              platform={platform}
              leagueId={leagueId}
              keep={
                <>
                  {keepCard(props, leagueId, [lineup.loaded, advice.loaded])}
                  <GoalLine {...props} leagueId={leagueId} kept={goals} />
                </>
              }
              news={newsLine(props, username, lineup.loaded, advice.loaded)}
              later={laterCards(props, username, lineup.loaded, advice.loaded)}
              preview={previewLink(props, leagueId, mine, lineup.kept)}
              watch={watch}
              asking={{ fetch, serverUrl, token, platform, leagueId, username }}
              justNow={
                <JustNowLater
                  {...{ serverUrl, fetch, token, platform, leagueId, username }}
                  lineup={lineup.kept === true ? null : mine}
                  now={props.now()}
                />
              }
              onOpen={props.onOpenTab ?? (() => undefined)}
              onAgain={again}
              now={props.now()}
            />
          </LineupGains>
        </MarkedLeague>
      </WithBoth>
    </ChanceContext.Provider>
  );
}

/** The tab's page (later-tabs.tsx says what it is called). */
export const thisWeekPage: LeagueTab["panel"] = (props) => (
  <PicturesFrom platform={props.platform}>
    <ThisWeekPanel {...props} />
  </PicturesFrom>
);
