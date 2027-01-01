/**
 * The Lineup tab: the chance to beat this week's opponent, empty or injured starters,
 * the changes to make, a riskier or safer player when that really raises the chance,
 * close calls and the best lineup (docs/LINEUP.md). A guillotine league shows the chance to
 * survive the week instead, and every living team's risk. The odds are estimates from
 * projections. Nothing here changes a lineup on the platform by itself (HandOff.tsx).
 */
import { oldScores } from "./matchup-words";
import { AgainButton } from "../site/AgainButton";
import { Tap, TapName } from "../player/Tap";
import { Problem } from "../site/Problem";
import { Icon } from "../site/Icon";
import { GoLink, type Go } from "./GoLink";
import { HandPart, useHandOff, type Hand } from "./hand-off";
import {
  AllMarked,
  DoneButton,
  DoneLines,
  MarkNote,
  MarkedLeague,
  useUnmarked,
  type MarkedJob,
} from "./marked";
import { changeMark, holeMark } from "./this-week";
import type { ComponentChildren, ComponentProps, JSX, RefObject } from "preact";
import { createContext } from "preact";
import { useContext, useEffect, useRef, useState } from "preact/hooks";
import { OnlyPages } from "./limit";

import type {
  AutoSubOut,
  LineupHoleOut,
  LineupLiveOut,
  LineupOut,
  LineupPlayerOut,
  LineupRiskOut,
  LineupSurviveOut,
  LineupSwapOut,
  WaiverAdvice,
  WaiverMove,
} from "../core/api.gen";
import { spares } from "./Bench";
import { BestLineupTable } from "./BestLineup";
import { BothContext } from "./both";
import { AFTER, AfterDrop, goUnder } from "./OverRosterCard";
import { MatchupCard, ScoresNote } from "./MatchupCard";
import { ScorePin } from "./ScorePin";
import { WithBoth } from "./WithBoth";
import { BYE_HEADING, onBye } from "./playoff-week";
import { hasStandings, isSettled } from "./guillotine-week";
import { TeamTap } from "./TeamTap";
import { ShareLineup } from "../share/ShareLineup";
import { Sure } from "./Sure";
import { PicturesFrom } from "./pics";
import { RainNote } from "./counted";
import {
  dayAndTime,
  deadline,
  goalOf,
  holeMove,
  lineupMove,
  MoveRow,
  swapPlayers,
  type Goal,
} from "./move-row";
import { StatusTag } from "../ui/StatusTag";
import { shortName } from "../core/short-name";
import { CompareAny } from "./CompareAny";
import { ComparePanel } from "./ComparePanel";
import { COUNTS_ITSELF } from "./best-ball";
import { NO_ONE_THERE, coverMoves, coverTexts, pickupListed } from "./cover";
import type { Asking } from "./find-player";
import { hasStillFree } from "./still-free";
import { FixRow, holeRowId } from "./fix-row";
import { LineupGains } from "./gain";
import { counted, livePaceMs, liveWords } from "./live-pace";
import { loadLineup, type LoadedLineup } from "./lineup-load";
import { WhatChanged, lineupItemHolds, swapKey, useNews, whatChanged } from "./what-changed";
import {
  Freshness,
  Since,
  type Fresh,
  type KeptAnswers,
  type LiveRead,
  useLiveRead,
} from "./keep-current";
import { DEFENDER_SLOTS, defenderHole, unratedSpot } from "../core/idp";
import {
  chosenLeague,
  ageText,
  canTryAgain,
  loadAdvice,
  loadEspnAdvice,
  weeklySourceText,
  type LeagueFetch,
  type Platform,
} from "./load";
import { chance, RAIN_RETRY_MS, ReadAt, scoresMissing } from "./lineup-words";
import { NoLeague, useChosenLeague } from "./Moves";
import { isOld } from "./age";
import { ChanceContext } from "./chance-seen";
import { PhoneAlerts } from "./PhoneAlerts";
import { knownPlay } from "./kind";
import type { TextStore } from "../dashboard/remembered";
import type { LeagueTab, TabProps } from "./types";
import { keptLineup } from "./kept";
import { keptLineupLine } from "./stale-lineup";
import { Loading } from "./Loading";
import { useShort } from "./two-columns";
import { About } from "../site/About";
import { useSlide } from "../ui/motion";
import { Stale } from "./Stale";
import { NeedsKey } from "./NeedsKey";

export interface LineupProps {
  /** "Weeks ahead", placed by the view on a laptop. */
  readonly ahead?: JSX.Element | undefined;
  /** Show the small "Phone alerts" link in the heading (the card is below). */
  readonly alertsLink?: boolean;
  /** Called once the lineup has arrived or failed (the page below it waits for that). */
  readonly onSettled?: ((knockedOut: boolean, failed: boolean) => void) | undefined;
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
  /** Where jobs marked done and the last lineup shown here are kept; without it neither is. */
  readonly storage?: TextStore;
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
  /** Who is asking, for the line naming who is free and still plays (StillFree.tsx). */
  readonly asking?: Asking;
}
const PickupContext = createContext<Pickups>({ advice: null });
/** Opens the list of moves to make on the league's site; absent where there is none. */
const SetContext = createContext<(() => void) | undefined>(undefined);

interface PickupState {
  /** What the answer is for: a new league starts from empty. */
  readonly key: string;
  readonly advice: WaiverAdvice | null;
  readonly status: "idle" | "looking" | "failed";
  readonly retry: boolean;
}

/** The league's Waivers answer, asked for only when a spot has nobody on the bench to fill
 * it, so every other visit costs nothing. */
function usePickups(props: LineupProps, read: LiveRead<LoadedLineup>): Pickups {
  // The last visit's lineup is on screen for a moment: only the new one says who is missing.
  const loaded = read.kept === true ? null : read.loaded;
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

/** What the tab's parts share: the pickups and the jobs marked done. */
function Providers(props: {
  readonly of: LineupProps;
  readonly lineup: LineupOut;
  readonly pickups: ComponentProps<typeof PickupContext.Provider>["value"];
  readonly children: ComponentChildren;
}): JSX.Element {
  const { storage, token, platform, leagueId, now } = props.of;
  return (
    <PickupContext.Provider value={props.pickups}>
      <MarkedLeague {...{ storage, token, platform, leagueId }} lineup={props.lineup} now={now()}>
        {props.children}
      </MarkedLeague>
    </PickupContext.Provider>
  );
}

/** Over the last visit's lineup: a spot nobody can fill waits for the new check. */
function notChecked(failed: boolean): Pickups {
  return { advice: null, status: failed ? "failed" : "looking" };
}

/** What is kept of this lineup on the device; `null` without storage. */
function keptFor(props: LineupProps): KeptAnswers<LoadedLineup> | null {
  const { storage, token, platform, leagueId, username } = props;
  return storage === undefined
    ? null
    : keptLineup({ storage, token, platform, leagueId, username });
}

/** The rain forecast was still being read: ask once more, by itself, in a few seconds.
 * Returns whether that ask is behind us. */
export function useRainAgain(read: LiveRead<LoadedLineup>, retryMs: number | undefined): boolean {
  const { loaded, ask } = read;
  const [asked, setAsked] = useState(false);
  // The answer changes `loaded`, which starts this effect again, sometimes before the ask
  // itself comes back: the count is kept outside the effect, or the page asks a third time
  // (issue #1095).
  const done = useRef(false);
  const pending = loaded?.kind === "ok" && loaded.lineup.rainPending;
  useEffect(() => {
    if (!pending || asked) return undefined;
    const timer = setTimeout(() => {
      if (done.current) return;
      // Quietly: the lineup stays on the screen, and only a good answer replaces it.
      // "Asked" is set once the answer is in, so a slow answer isn't thrown away.
      void ask().then((result) => {
        // "skipped": another read was already under way; its answer carries the rain too.
        if (result === "skipped") return;
        done.current = true;
        setAsked(true);
      });
    }, retryMs ?? RAIN_RETRY_MS);
    return () => clearTimeout(timer);
  }, [pending, asked, retryMs, ask, loaded]);
  return asked;
}

/** The sheet's moves are the ones still to do; what it reads them against is everything. */
function LineupHand(props: {
  readonly lineup: LineupOut;
  readonly of: LineupProps;
  readonly hand: Hand;
  readonly check: () => Promise<unknown>;
}): JSX.Element | null {
  const { platform, leagueId, now, fetch, serverUrl, token } = props.of;
  const todo = useUnmarked(props.lineup).lineup;
  if (!props.hand.open) return null;
  return (
    <HandPart
      show={({ LineupHandOff }) => (
        <LineupHandOff
          go={{ platform, leagueId }}
          lineup={props.lineup}
          todo={todo}
          server={{ fetch, serverUrl, token }}
          check={props.check}
          onClose={props.hand.close}
          now={now}
        />
      )}
    />
  );
}

/** The sheet of moves, and the way to it for the rows below. */
function Handing(props: {
  readonly lineup: LineupOut;
  readonly of: LineupProps;
  readonly hand: Hand;
  readonly read: LiveRead<LoadedLineup>;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { lineup, hand, read } = props;
  const offered = read.kept !== true && canSet(props.of.platform, lineup);
  return (
    <>
      <LineupHand lineup={lineup} of={props.of} hand={hand} check={read.ask} />
      <SetContext.Provider value={offered ? hand.show : undefined}>
        {props.children}
      </SetContext.Provider>
    </>
  );
}

/** Whether there is a move to list: somebody to start, on a site we can hand over to. */
function canSet(platform: Platform, lineup: LineupOut): boolean {
  if (platform === "yahoo") return false;
  return (
    lineup.changes.some((swap) => swap.start !== null) ||
    lineup.holes.some((hole) => (hole.fix?.start ?? null) !== null)
  );
}

/** A team with no lineup left to set: knocked out, or the season is over. */
const noLineupLeft = (loaded: LoadedLineup | null): boolean =>
  isGone(loaded) || (loaded?.kind === "stale" && loaded.over === true);

/** The tab's answer, read fresh for a while after the sheet of moves was opened. */
function useLineupRead(props: LineupProps) {
  const { serverUrl, fetch, token, platform, leagueId, username, now } = props;
  const key = [serverUrl, token, platform, leagueId, username ?? ""].join("\u0000");
  const hand = useHandOff(key, now);
  const read = useLiveRead<LoadedLineup>({
    key,
    read: (refresh) =>
      loadLineup(
        ...([fetch, serverUrl, token, platform, leagueId, username] as const),
        undefined,
        refresh || hand.fresh(),
      ),
    now,
    // A "not in season" answer is a state (stale), not a lost read.
    replaces: (answer) => answer.kind !== "problem" || answer.gone === true,
    pace: (shown) => (shown.kind === "ok" ? livePaceMs(shown.lineup, platform, now()) : null),
    kept: keptFor(props),
  });
  return { read, hand };
}

export function Lineup(props: LineupProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, username, now } = props;
  const { read, hand } = useLineupRead(props);
  const { loaded, refresh: again } = read;
  const news = useNews(
    loaded?.kind === "ok" ? loaded.lineup : null,
    read.arrivedAt,
    whatChanged,
    lineupItemHolds,
  );
  const checked = usePickups(props, read);
  const pickups = read.kept === true ? notChecked(read.failed) : checked;
  const asked = useRainAgain(read, props.rainRetryMs);
  const settled = loaded !== null;
  const gone = noLineupLeft(loaded);
  const failed = loaded?.kind === "problem";
  useEffect(() => {
    if (settled) props.onSettled?.(gone, failed);
  }, [settled, gone, failed]);
  if (loaded === null)
    return (
      <Loading shape="tab" onAgain={read.restart}>
        Working out your lineup…
      </Loading>
    );
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale")
    return (
      <Stale
        message={loaded.message}
        leagueId={leagueId}
        over={loaded.over}
        onAgain={loaded.over === true || loaded.waiting === true ? undefined : again}
      />
    );
  if (loaded.kind !== "ok") {
    return <Problem page what="your lineup" message={loaded.message} onRetry={again} />;
  }
  const { onOpenTab } = props;
  const open = onOpenTab === undefined ? undefined : (): void => onOpenTab("waivers");
  return (
    <Providers
      of={props}
      lineup={loaded.lineup}
      pickups={{
        ...pickups,
        open,
        asking: { fetch, serverUrl, token, platform, leagueId, username },
      }}
    >
      <Handing lineup={loaded.lineup} of={props} hand={hand} read={read}>
        <WithBoth
          {...{ serverUrl, fetch, token, platform, leagueId, username, onOpenTab }}
          lineup={loaded.lineup}
          read={read}
          pickup={pickupListed(loaded.lineup, pickups.advice)}
          tab="Lineup"
        >
          <LineupView
            lineup={loaded.lineup}
            onOpenTab={onOpenTab}
            platform={platform}
            now={now()}
            leagueId={leagueId}
            onRefresh={again}
            read={read}
            rainAsked={asked}
            kept={read.kept === true}
            {...(props.alertsLink === true ? { aside: <AlertsLink /> } : {})}
            notice={<Freshness read={read} what="a newer lineup" keptText={keptLineupLine} />}
            compare={compareFold(props, loaded.lineup)}
            ahead={props.ahead}
            news={<WhatChanged news={news.news} now={now()} onDismiss={news.dismiss} />}
          />
        </WithBoth>
      </Handing>
    </Providers>
  );
}

/** "Compare two of your players", read anew for another league or week. */
function compareFold(props: LineupProps, lineup: LineupOut): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, username, now } = props;
  return (
    <CompareAny
      key={`${platform}-${leagueId}-${lineup.week}`}
      {...{ serverUrl, fetch, token, platform, leagueId, username, lineup }}
      now={now()}
    />
  );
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
    ...spares(lineup),
    ...lineup.holes.map((hole) => hole.player),
    ...swaps.flatMap(swapPlayers),
  ];
}

/** The button to Waivers: under the first spot with no fix, and only once we know that there
 * is a pickup to see. */
function pickupOpener(first: boolean | undefined, cover: string, pickups: Pickups) {
  const known = cover !== "" || pickups.status !== "idle";
  return first === true && known ? pickups.open : undefined;
}

/** Where a spot nobody fits looks for a free player, when the pickups have nobody. */
function freeAsk(pickups: Pickups, cover: string) {
  const { asking, advice, open } = pickups;
  if (cover !== "" || asking === undefined || !hasStillFree(advice, asking.platform)) return {};
  return { asking, onMore: open, advice };
}

function HoleItem(props: {
  readonly hole: LineupHoleOut;
  readonly goal: Goal;
  /** What the Waivers tab lists for this spot, "" for none (see `coverTexts`). */
  readonly cover: string;
  /** The pickup `cover` names. */
  readonly coverMove: WaiverMove | null;
  readonly site: Go["platform"] | undefined;
  /** The first spot nobody on the bench fits: only it has the way to Waivers, one for all. */
  readonly first: boolean;
}): JSX.Element {
  const { hole, cover } = props;
  const pickups = useContext(PickupContext);
  if (hole.fix !== null) {
    return (
      <li class="otl-swap otl-row otl-hole" data-row>
        <MoveRow move={holeMove(hole, props.goal)} />
        <DoneButton mark={holeMark(hole)} what={holeMove(hole, props.goal).first.text} />
      </li>
    );
  }
  // A defender spot we have no numbers for, or that was checked and nobody free fills.
  const defender =
    unratedSpot(hole.slot, props.site) ||
    (DEFENDER_SLOTS.includes(hole.slot) &&
      cover === "" &&
      pickups.status !== "looking" &&
      pickups.status !== "failed");
  const looked =
    pickups.status === "looking"
      ? " Looking on waivers…"
      : pickups.status === "idle"
        ? ""
        : cover === ""
          ? " Couldn't check for free players."
          : " Couldn't check again, so he may be gone.";
  const open = pickupOpener(props.first, cover, pickups);
  const none = `${NO_ONE_THERE}${cover === "" ? "" : ` ${cover}`}${looked}`;
  return (
    <li
      class="otl-swap otl-hole"
      data-row
      id={hole.player === null ? undefined : holeRowId(hole.player.playerId)}
      tabIndex={-1}
    >
      <FixRow
        hole={hole}
        goal={props.goal}
        words={defender ? defenderHole(props.site) : none}
        {...freeAsk(pickups, cover)}
      />
      {props.first && pickups.again !== undefined && (
        <AgainButton what="free players" onClick={pickups.again} />
      )}
      {open !== undefined && (
        <button type="button" class="ot-btn" data-wrap="true" onClick={open}>
          See the pickup on Waivers
        </button>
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

/** When an ESPN league was last read there; `null` for any other league. */
export function espnVisit(lineup: LineupOut, platform: Platform | undefined): string | null {
  return platform === "espn" ? lineup.projectionsAt : null;
}

/** What the matchup says beyond its bar: why there are no odds, or whom you play against
 * in a guillotine league. */
function MatchupNotes(props: { readonly lineup: LineupOut }): JSX.Element | null {
  const { lineup } = props;
  const { survive } = lineup;
  // Where each team stands is the card's own line (MatchupCard), when the server says.
  if (survive) {
    if (survive.teamsLeft >= 2 && hasStandings(survive)) return null;
    return <SurvivalNotes lineup={lineup} survive={survive} />;
  }
  if (lineup.oddsSet !== null && lineup.oddsBest !== null) return null;
  return (
    <>
      <p>{lineup.noOdds}</p>
      {lineup.best.length > 0 && (
        <p class="otl-note">Your lineup as set projects {lineup.pointsSet.toFixed(1)}.</p>
      )}
    </>
  );
}

/** The matchup first, with what games have begun to say. */
function Matchup(props: {
  readonly aside: JSX.Element | null;
  readonly lineup: LineupOut;
  readonly now: number;
  readonly platform: Platform | undefined;
  readonly kept: boolean;
}): JSX.Element {
  const { lineup, now } = props;
  const left = useUnmarked(lineup).lineup;
  const changes = left.changes.length + left.holes.filter((hole) => hole.fix !== null).length;
  const { advice } = useContext(PickupContext);
  const short = useShort();
  return (
    <>
      <MatchupCard
        pickup={pickupListed(lineup, advice)}
        lineup={lineup}
        changes={changes}
        title={`Week ${lineup.week} lineup`}
        aside={props.aside}
        small={short}
        scope={short && oldScores(lineup) !== null ? "" : scoresMissing(lineup.live)}
        site={props.platform}
        kept={props.kept}
        old={props.kept}
      >
        <MatchupNotes lineup={lineup} />
        {isOld(lineup.projectionsAt, now) && (
          <p class="otl-note">Projections {ageText(lineup.projectionsAt, now)}.</p>
        )}
      </MatchupCard>
      <ScorePin lineup={lineup} />
    </>
  );
}

/** What to know before acting on the lineup: the server's notes, and a forecast on the way. */
function Notes(props: { readonly lineup: LineupOut; readonly rainAsked?: boolean }): JSX.Element {
  const { lineup } = props;
  return (
    <div class="otl-notes">
      {lineup.notes
        .filter((note) => lineup.bestBall !== true || note !== COUNTS_ITSELF)
        .map((note) => (
          <p key={note} class="otl-note">
            {note}
          </p>
        ))}
      {lineup.rainPending && (
        <p class="otl-note">
          {props.rainAsked === true
            ? "The rain forecast isn't in yet, so this lineup leaves it out. Reload in a minute."
            : "Still reading the rain forecast. This page will update."}
        </p>
      )}
    </div>
  );
}

/** Everything that explains the tab's numbers, each thing once, with Refresh. */
const MARK_WORDS =
  "The mark after an opponent is where that defense stands for points given up to the " +
  "position: ▲ among the ten that give up the most, ▼ among the ten that give up the fewest. " +
  "Expected points already count the opponent.";

function AboutLineup(props: {
  readonly lineup: LineupOut;
  readonly platform?: Platform;
  readonly now: number;
  readonly onRefresh: () => void;
  readonly read: Fresh | undefined;
}): JSX.Element {
  const { lineup } = props;
  const source = weeklySourceText(lineup.weeklySource);
  return (
    <About
      state={
        <Since
          read={props.read}
          at={lineup.projectionsAt}
          now={props.now}
          visit={espnVisit(lineup, props.platform)}
        />
      }
    >
      <ScoresNote lineup={lineup} />
      <p>
        <button
          type="button"
          class="otl-refresh"
          data-busy={props.read?.checking === true}
          onClick={props.onRefresh}
        >
          Refresh
        </button>
      </p>
      <Sure lineup={lineup} lateBid={null} platform={props.platform} always />
      <ReadAt lineup={lineup} platform={props.platform} />
      <MarkNote
        jobs={[...lineup.changes.map(changeMark), ...lineup.holes.map(holeMark)].map((mark) =>
          mark === undefined ? {} : { mark },
        )}
      />
      {source !== "" && <p>{source}</p>}
      {lineup.closeCalls.length === 0 && noRiskText(lineup) !== null && <p>{noRiskText(lineup)}</p>}
      {lineup.changes.length > 1 && lineup.changes.some((swap) => swap.moves.length > 0) && (
        <p>Each change is worked out on its own. The lineup below shows where everyone ends up.</p>
      )}
      {lineup.live?.rough && (
        <p>
          Games are in progress, so these odds are rough
          {props.platform === "sleeper" || counted(lineup)
            ? "; they move with the scores."
            : ". Refresh to update."}
        </p>
      )}
      {lineup.best.some((seat) => seat.player?.meets !== undefined) && <p>{MARK_WORDS}</p>}
      <RainNote players={shownPlayers(lineup)} />
      {lineup.best.length > 0 && (
        <p>
          Odds and ranges are estimates from this week's projections and how far real scores have
          landed from them. A range covers 8 weeks in 10. Once a game starts its players are locked
          and their scores count{liveWords(props.platform, counted(lineup))}. Handcuff never changes
          your lineup: make changes on your league's site.
        </p>
      )}
    </About>
  );
}

function SurvivalNotes(props: {
  readonly lineup: LineupOut;
  readonly survive: LineupSurviveOut;
}): JSX.Element {
  const { lineup, survive } = props;
  if (survive.teamsLeft < 2) return <p>You're the last team standing.</p>;
  return (
    <p class="otl-note">
      No opponent: the lowest of {survive.teamsLeft} scores is out. Your lineup as set projects{" "}
      {lineup.pointsSet.toFixed(1)}.
    </p>
  );
}

/** Every living team, as the server sorts them: highest risk first. Once the week is
 * decided, lowest score first and no chances. */
function AtRisk(props: { readonly survive: LineupSurviveOut }): JSX.Element {
  const { survive } = props;
  if (!hasStandings(survive)) return <RiskTable survive={survive} />;
  const settled = isSettled(survive);
  const teams = settled
    ? [...survive.teams].sort((a, b) => (a.points ?? 0) - (b.points ?? 0))
    : survive.teams;
  return (
    <section class="ots-card" aria-labelledby="otl-lineup-risk">
      <h2 id="otl-lineup-risk">{settled ? "How the week ended" : "Who could go out"}</h2>
      <p class="otl-note">
        {settled
          ? "Every team's final score, lowest first."
          : "Each team's chance of the lowest score this week, with lineups as set now."}
      </p>
      <ul class="otl-risks">
        {teams.map((team, i) => (
          <RiskRow key={`${team.teamId}-${i}`} team={team} settled={settled} />
        ))}
      </ul>
    </section>
  );
}

/** A team's disc and name, its score so far (else its projection alone), and its chance. */
function RiskRow(props: { readonly team: LineupRiskOut; readonly settled: boolean }): JSX.Element {
  const { team, settled } = props;
  const scored = typeof team.points === "number";
  const under = settled
    ? ""
    : [
        `projected ${team.projected.toFixed(1)}`,
        typeof team.left === "number" ? `${team.left} left` : "",
      ]
        .filter(Boolean)
        .join(" · ");
  return (
    <li class={team.mine ? "otl-risk otl-mine" : "otl-risk"}>
      <TeamTap team={Number(team.teamId)} name={team.team} mine={team.mine} size="s" alone />
      <span class="otl-risk-who">
        <span>
          {team.team}
          {team.mine && " (you)"}
        </span>
        {under !== "" && <small>{under}</small>}
      </span>
      {scored && <span class="otl-risk-pts">{team.points?.toFixed(1)}</span>}
      {!settled && (
        <span class="otl-risk-chance">
          {chance(team.chanceOut)} <small>out</small>
        </span>
      )}
    </li>
  );
}

/** An older server says only the chances. */
function RiskTable(props: { readonly survive: LineupSurviveOut }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otl-lineup-risk">
      <h2 id="otl-lineup-risk">Who could go out</h2>
      <p class="otl-note">
        Each team's chance of the lowest score this week, with lineups as set now.
      </p>
      <table class="otl-table">
        <caption class="ot-sr">Each team's chance of going out</caption>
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

const holeKey = (hole: LineupHoleOut, i: number): string =>
  `${hole.slot}-${i}-${hole.player?.playerId ?? ""}`;

interface ToDoProps {
  readonly lineup: LineupOut;
  /** The lineup is the last visit's, kept on this device. */
  readonly kept: boolean;
  readonly go?: Go;
}

/** The spots to fix, each a row. */
function HoleRows(props: ToDoProps): JSX.Element {
  const { holes } = props.lineup;
  const { advice } = useContext(PickupContext);
  const covers = coverTexts(holes, advice);
  const moves = coverMoves(holes, advice);
  const firstStuck = holes.findIndex(
    (hole, i) =>
      hole.fix === null &&
      !unratedSpot(hole.slot, props.go?.platform) &&
      !(DEFENDER_SLOTS.includes(hole.slot) && (covers[i] ?? "") === ""),
  );
  return (
    <>
      {holes.map((hole, i) => (
        <HoleItem
          key={holeKey(hole, i)}
          hole={hole}
          goal={goalOf(props.lineup)}
          cover={covers[i] ?? ""}
          coverMove={moves[i] ?? null}
          first={i === firstStuck}
          site={props.go?.platform}
        />
      ))}
    </>
  );
}

function ChangeRows(props: ToDoProps): JSX.Element {
  return (
    <>
      {props.lineup.changes.map((swap) => (
        <li key={swapKey(swap)} class="otl-swap" data-row>
          <ComparePanel
            swap={swap}
            site={props.go?.platform}
            options={{ close: false, time: dayAndTime }}
          >
            <MoveRow move={lineupMove(swap, goalOf(props.lineup))} />
          </ComparePanel>
          <DoneButton
            mark={changeMark(swap)}
            what={lineupMove(swap, goalOf(props.lineup)).first.text}
          />
        </li>
      ))}
    </>
  );
}

/** A card of rows, red where a starter who can't score can end the season. */
function RowsCard(props: {
  readonly lineup: LineupOut;
  readonly title: string;
  /** The rows hold a spot to fix. */
  readonly holes: boolean;
  readonly rows: ComponentChildren;
  readonly children?: ComponentChildren;
}): JSX.Element {
  const { holes } = props;
  const danger = holes && goalOf(props.lineup) === "survival";
  const id = holes ? "otl-lineup-holes" : "otl-lineup-changes";
  return (
    <section
      class={danger ? "ots-card otl-danger" : "ots-card"}
      data-tone={danger ? "danger" : undefined}
      aria-labelledby={id}
    >
      <h2 id={id} tabIndex={-1}>
        {props.title}
      </h2>
      {danger && <p class="otl-warning">A starter who can't score can end your season.</p>}
      <ul class="otl-swaps">{props.rows}</ul>
      {props.children}
    </section>
  );
}

/** Nothing to change, where that is known. */
function Fine(props: ToDoProps): JSX.Element | null {
  const { startersKnown, holes, changes } = props.lineup;
  if (props.lineup.bestBall === true) return <p class="ots-card otl-fine">{COUNTS_ITSELF}</p>;
  if (!startersKnown || holes.length > 0 || changes.length > 0) return null;
  return <NothingToChange lineup={props.lineup} kept={props.kept} />;
}

/** The headings of the spots to fix and of the changes. Under the card of a team over its
 * limit, whichever comes first says that it waits. */
function titlesOf(lineup: LineupOut, short: boolean): readonly [string, string] {
  const changes = "Changes to make";
  const holes = lineup.holes.length > 0;
  const first = holes ? (short ? "Do now" : "Fix first") : changes;
  return [lineup.overRoster ? AFTER : first, holes || !lineup.overRoster ? changes : AFTER];
}

/** What was marked done, in a card of its own under what is left. */
function Marked(props: {
  readonly jobs: readonly MarkedJob[];
  readonly left: LineupOut;
}): JSX.Element | null {
  const { jobs, left } = props;
  if (jobs.length === 0) return null;
  return (
    <section class="ots-card" aria-label="Marked done">
      {left.holes.length === 0 && left.changes.length === 0 && <AllMarked count={jobs.length} />}
      <DoneLines jobs={jobs} />
    </section>
  );
}

function ToDo(all: ToDoProps): JSX.Element {
  const short = useShort();
  const onSet = useContext(SetContext);
  const { lineup, marked } = useUnmarked(all.lineup);
  const props = { ...all, lineup };
  const { go } = props;
  const holes = lineup.holes.length > 0;
  const changes = lineup.changes.length > 0;
  const subs = hasAutoSubs(lineup);
  const [first, second] = titlesOf(lineup, short);
  const holeRows = <HoleRows {...props} />;
  const changeRows = <ChangeRows {...props} />;
  // In one column all there is to do stands in one card, in the same order, with one button.
  if (short && (holes || changes)) {
    return (
      <>
        <RowsCard
          lineup={lineup}
          title={first}
          holes={holes}
          rows={
            <>
              {holeRows}
              {changeRows}
            </>
          }
        >
          <AutoSubs lineup={lineup} within />
          <GoLink go={go} onSet={onSet} />
        </RowsCard>
        {marked.length === 0 && <Fine {...props} />}
        <Marked jobs={marked} left={lineup} />
      </>
    );
  }
  return (
    <>
      {holes && (
        <RowsCard lineup={lineup} title={first} holes rows={holeRows}>
          {!changes && !subs && <GoLink go={go} onSet={onSet} />}
        </RowsCard>
      )}
      {changes && (
        <RowsCard lineup={lineup} title={second} holes={false} rows={changeRows}>
          {!subs && <GoLink go={go} onSet={onSet} />}
        </RowsCard>
      )}
      {marked.length === 0 && <Fine {...props} />}
      <Marked jobs={marked} left={lineup} />
      <AutoSubs lineup={lineup} />
      {/* After the auto-subs, when there are some. */}
      {subs && <GoLink go={go} onSet={onSet} />}
    </>
  );
}

function NothingToChange(props: {
  readonly lineup: LineupOut;
  readonly kept: boolean;
}): JSX.Element {
  const { lineup, kept } = props;
  return (
    <p class="ots-card otl-fine">
      <span class="otl-fine-mark" aria-hidden="true">
        <Icon name={kept && !lineup.bestBall ? "clock" : "check"} />
      </span>
      <span>
        {kept
          ? "Nothing to change at the last check. Looking for anything newer."
          : lineup.fine
            ? "Your lineup is fine. Changing it would add too few points to matter; see Close calls."
            : "Your set lineup already has the most projected points."}
      </span>
    </p>
  );
}

/** Whether someone is to be named as an auto-sub: the list is missing when nobody is. */
function hasAutoSubs(lineup: LineupOut): boolean {
  const named: readonly AutoSubOut[] | undefined = lineup.autoSubs;
  return named !== undefined && named.length > 0;
}

/** Sleeper leagues with auto-subs on: whom to name for a Questionable starter. The server
 * leaves the list out when there is no one to name, so it may be missing. */
function AutoSubs(props: {
  readonly lineup: LineupOut;
  /** At the end of the card that lists the changes, not in one of its own. */
  readonly within?: boolean;
}): JSX.Element | null {
  const pairs: readonly AutoSubOut[] | undefined = props.lineup.autoSubs;
  if (pairs === undefined || pairs.length === 0) return null;
  const first = deadline(pairs.map((pair) => ({ ...pair.starter, kickoff: pair.before })));
  const within = props.within === true;
  const Title = within ? "h3" : "h2";
  return (
    <section class={within ? "otl-subs" : "ots-card"} aria-labelledby="otl-lineup-subs">
      <Title id="otl-lineup-subs">Auto-subs</Title>
      <ul class="otl-swaps">
        {pairs.map((pair) => (
          <li key={`${pair.starter.playerId}-${pair.sub.playerId}`} class="otl-swap">
            <p class="otl-line otl-face-line ot-taps">
              <Tap player={pair.sub} />
              <span>
                Name <strong>{pair.sub.name}</strong> for{" "}
                <strong>
                  <TapName player={pair.starter} />
                </strong>{" "}
                <StatusTag status="Questionable" />. If he's ruled out, {pair.sub.name} goes in by
                himself.
              </span>
            </p>
          </li>
        ))}
      </ul>
      <p class="otl-window">
        Set this in Sleeper's phone app{first === null ? "" : ` before ${dayAndTime(first)}`}. We
        can't see subs you've already named.
      </p>
    </section>
  );
}

/** No riskier pick. With a lineup called fine, the best one isn't the set one, so no
 * claim that it is also the best chance. */
function noRiskText(lineup: LineupOut): string | null {
  // In best ball nobody is picked.
  if (lineup.bestBall === true) return null;
  if (lineup.upside !== null || lineup.best.length === 0 || !hasOdds(lineup)) return null;
  const aim = goalOf(lineup) === "survival" ? "survive" : "win";
  return lineup.fine
    ? "No riskier pick helps this week."
    : `No riskier pick helps this week: the best projected lineup is also your best chance to ${aim}.`;
}

/** Whether there is a chance to win, or teams left to outlast. */
function hasOdds(lineup: LineupOut): boolean {
  return lineup.survive ? lineup.survive.teamsLeft > 1 : lineup.oddsBest !== null;
}

/** Who for whom: "J. Meyers over Z. Flowers", with how many more there are. */
function choiceLine(swaps: readonly LineupSwapOut[], goal: Goal): string {
  const [first] = swaps;
  if (first === undefined) return "";
  const names = [first.start, first.sit].flatMap((p) =>
    p === null ? [] : [shortName(p.name, p.position)],
  );
  const who = names.length === 2 ? names.join(" over ") : lineupMove(first, goal, true).first.text;
  return swaps.length === 1 ? who : `${who}, and ${swaps.length - 1} more`;
}

/** A choice besides the best lineup: a card of its own, or, in one column, one line that
 * says who and what it is worth and opens to the whole of it. */
function Choice(props: {
  readonly short: boolean;
  readonly id: string;
  readonly title: string;
  readonly line: string;
  readonly worth: string | null;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { short, id, title, line, worth, children } = props;
  if (!short) {
    return (
      <section class="ots-card" aria-labelledby={id}>
        <h2 id={id}>{title}</h2>
        {children}
      </section>
    );
  }
  return (
    <details class="otl-option">
      <summary>
        <span class="otl-option-words">
          <strong id={id}>{title}</strong> <span class="otl-note">{line}</span>
        </span>{" "}
        <span class="otl-option-worth">{worth}</span>
      </summary>
      {children}
    </details>
  );
}

function Risk(props: { readonly lineup: LineupOut; readonly short: boolean }): JSX.Element | null {
  const { upside } = props.lineup;
  const board = props.lineup.live ?? null;
  const standing = board === null ? null : standingText(board);
  const goal = goalOf(props.lineup);
  if (upside === null || !hasOdds(props.lineup)) return null;
  return (
    <Choice
      short={props.short}
      id="otl-lineup-upside"
      title={upside.kind === "safer" ? "Play it safer" : "Take more upside"}
      line={choiceLine([upside.swap], goal)}
      worth={lineupMove(upside.swap, goal, true).span}
    >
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
      <div class="otl-lone">
        <div class="otl-swap otl-row">
          <MoveRow move={lineupMove(upside.swap, goal, true)} />
        </div>
      </div>
    </Choice>
  );
}

/** The league whose own page a change is made on, once both halves of its name are known. */
const whereToSet = (platform: Platform | undefined, leagueId: string | undefined) =>
  platform === undefined || leagueId === undefined ? undefined : { platform, leagueId };

/** With something to do and other choices too, the right column of a laptop would run far
 * past the lineup: the choices go under it. */
const busy = (lineup: LineupOut): boolean =>
  lineup.holes.length + lineup.changes.length > 0 && hasChoices(lineup);

export function LineupView(props: {
  readonly lineup: LineupOut;
  readonly onOpenTab?: ((id: string) => void) | undefined;
  readonly platform?: Platform;
  /** The league's id, for the link to where the change is made. */
  readonly leagueId?: string;
  readonly now: number;
  readonly onRefresh: () => void;
  /** The live read behind `lineup`: whether it is being read again, and when it was. */
  readonly read?: Fresh | undefined;
  /** The page has already asked once more for the rain forecast. */
  readonly rainAsked?: boolean;
  readonly notice?: JSX.Element | null;
  /** The lineup is the last visit's, kept on this device. */
  readonly kept?: boolean;
  /** The line saying what is new since the last read (`WhatChanged`). */
  readonly news?: JSX.Element | null;
  /** Small, at the right end of the matchup's heading. */
  readonly aside?: JSX.Element | null;
  /** "Compare two of your players", under the best lineup or among the other options. */
  readonly compare?: JSX.Element;
  /** "Weeks ahead", in the right column of a laptop. */
  readonly ahead?: JSX.Element | undefined;
}): JSX.Element {
  const { lineup, compare, kept = false } = props;
  const go = whereToSet(props.platform, props.leagueId);
  const out = lineup.best.length === 0;
  const gone = lineup.knockedOut;
  const short = useShort();
  // What has been done goes, and everything under it moves up.
  const todo = [...lineup.holes.map(holeKey), ...lineup.changes.map(swapKey)];
  const left = useSlide<HTMLDivElement>(todo.join(), true);
  if (gone) {
    return (
      <div class="otl-lineup">
        {props.notice}
        <SeasonEnded week={gone.week} onOpenTab={props.onOpenTab} />
      </div>
    );
  }
  return (
    <AfterDrop over={lineup.overRoster} go={go} more={false}>
      <LineupGains lineup={lineup} current={!kept}>
        <div
          class="otl-lineup"
          data-wide={!out}
          data-busy={busy(lineup) || undefined}
          data-old={kept || undefined}
        >
          {props.notice}
          <Matchup
            lineup={lineup}
            now={props.now}
            aside={props.aside ?? null}
            platform={props.platform}
            kept={kept}
          />
          {!out && (
            <Columns
              lineup={lineup}
              slide={left}
              todo={todo.length}
              kept={kept}
              go={go}
              compare={compare}
              site={props.platform}
            />
          )}
          {!short && props.ahead && <div class="otl-lineup-ahead">{props.ahead}</div>}
          <Notes
            lineup={lineup}
            {...(props.rainAsked === undefined ? {} : { rainAsked: props.rainAsked })}
          />
          <div class="otl-lineup-about">
            <AboutLineup
              lineup={lineup}
              {...(props.platform ? { platform: props.platform } : {})}
              now={props.now}
              onRefresh={props.onRefresh}
              read={props.read}
            />
          </div>
          {props.news}
        </div>
      </LineupGains>
    </AfterDrop>
  );
}

const isGone = (loaded: LoadedLineup | null): boolean =>
  loaded?.kind === "ok" && loaded.lineup.knockedOut !== undefined;

/** A knocked-out team has no lineup: when it ended, and the way to the rest. */
function SeasonEnded(props: {
  readonly week: number | null;
  readonly onOpenTab?: ((id: string) => void) | undefined;
}): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otl-lineup-ended">
      <h2 id="otl-lineup-ended" data-page-heading>
        {props.week === null
          ? "Your season here has ended."
          : `Your season here ended in week ${props.week}.`}
      </h2>
      {props.onOpenTab && (
        <button type="button" class="ot-btn" onClick={() => props.onOpenTab?.("week")}>
          See who&apos;s still in
        </button>
      )}
    </section>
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
        const fold = title?.closest("details");
        if (fold) fold.open = true;
        title?.scrollIntoView({ block: "start" });
        title?.focus();
      }}
    >
      Phone alerts
    </button>
  );
}

function BestLineup(props: {
  readonly lineup: LineupOut;
  /** "Compare two of your players", at the foot of the card. */
  readonly children: ComponentChildren;
}): JSX.Element {
  return (
    <section class="ots-card otl-best" aria-labelledby="otl-lineup-best">
      <h2 id="otl-lineup-best" tabIndex={-1}>
        {props.lineup.bestBall === true ? "What counts this week" : "Best lineup"}
      </h2>
      <BestLineupTable lineup={props.lineup} />
      <div class="otl-best-foot">
        <ShareLineup lineup={props.lineup} />
        {props.children}
      </div>
    </section>
  );
}

/** Whether there is a choice to look at besides the best lineup. */
const hasChoices = (lineup: LineupOut): boolean =>
  lineup.closeCalls.length > 0 || (lineup.upside !== null && hasOdds(lineup));

function CloseCalls(props: {
  readonly lineup: LineupOut;
  readonly short: boolean;
  readonly site: string | undefined;
}): JSX.Element | null {
  const { lineup } = props;
  const { closeCalls } = lineup;
  const [closest] = closeCalls;
  if (closest === undefined) return null;
  const goal = goalOf(lineup);
  const noRisk = noRiskText(lineup);
  return (
    <Choice
      short={props.short}
      id="otl-lineup-close"
      title="Close calls"
      line={choiceLine(closeCalls, goal)}
      worth={lineupMove(closest, goal, true).points}
    >
      <p class="otl-note">
        {closeCalls.some((swap) => swap.pointsChange >= 0.05)
          ? "Swaps that add very little, or cost the least."
          : "Swaps that cost the least."}
      </p>
      <ul class="otl-swaps">
        {closeCalls.map((swap) => (
          <li key={`${swap.start?.playerId}-${swap.sit?.playerId}`} class="otl-swap">
            <ComparePanel swap={swap} site={props.site} options={{ close: true, time: dayAndTime }}>
              <MoveRow move={lineupMove(swap, goal, true)} />
            </ComparePanel>
          </li>
        ))}
      </ul>
      {noRisk !== null && <p class="otl-note">{noRisk}</p>}
    </Choice>
  );
}

/** What to do, the best lineup and what else there is to choose, then who could go out. A
 * knocked-out team has no seats and nothing to set: the matchup says why. */
function Columns(props: {
  readonly lineup: LineupOut;
  readonly slide: RefObject<HTMLDivElement | null>;
  /** How many spots and changes wait. */
  readonly todo: number;
  readonly kept: boolean;
  readonly go: ReturnType<typeof whereToSet>;
  readonly compare: JSX.Element | undefined;
  readonly site: string | undefined;
}): JSX.Element {
  const { lineup, compare } = props;
  const short = useShort();
  const todo = (
    <div key="todo" ref={props.slide} class="otl-lineup-left">
      {onBye(lineup) && props.todo > 0 && <h2 class="otl-anyway">{BYE_HEADING}</h2>}
      <ToDo lineup={lineup} kept={props.kept} {...goUnder(lineup.overRoster, props.go)} />
    </div>
  );
  const best = (
    <div key="best" class="otl-lineup-right">
      <BestLineup lineup={lineup}>{short && hasChoices(lineup) ? null : compare}</BestLineup>
    </div>
  );
  const low = (
    <div key="low" class="otl-lineup-low">
      <Lower lineup={lineup} short={short} compare={compare} site={props.site} />
    </div>
  );
  const risk = <Survivors key="risk" lineup={lineup} />;
  // The order read is the order seen: what to do first in one column, and on a laptop the
  // lineup's column before the right one.
  if (short) return <>{[todo, best, low, risk]}</>;
  return <>{busy(lineup) ? [risk, best, low, todo] : [risk, best, todo, low]}</>;
}

/** Who could go out: across the top on a laptop, after the other choices on a phone. */
function Survivors({ lineup }: { readonly lineup: LineupOut }): JSX.Element | null {
  const { survive } = lineup;
  if (!survive || survive.teamsLeft <= 1) return null;
  return (
    <div class="otl-lineup-risk">
      <AtRisk survive={survive} />
    </div>
  );
}

/** Below the best lineup: the near misses, the riskier pick, and who could go out. In one
 * column the first two are lines of one card, with any two players side by side after them. */
function Lower(props: {
  readonly lineup: LineupOut;
  readonly short: boolean;
  readonly compare: JSX.Element | undefined;
  readonly site: string | undefined;
}): JSX.Element {
  const { lineup, short } = props;
  const choices = (
    <>
      <CloseCalls lineup={lineup} short={short} site={props.site} />
      <Risk lineup={lineup} short={short} />
    </>
  );
  return (
    <>
      {short && hasChoices(lineup) ? (
        <section class="ots-card otl-options" aria-labelledby="otl-lineup-options">
          <h2 id="otl-lineup-options">Other options</h2>
          {choices}
          {props.compare}
        </section>
      ) : (
        choices
      )}
    </>
  );
}

function LineupPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  const both = useContext(BothContext);
  const whole = useContext(OnlyPages) === null;
  // The alerts card is drawn once the lineup is in: before that it would be the only thing on
  // the page, and jump down (#1204). A knocked-out team is offered no alerts about a lineup
  // it no longer has, and a lineup that didn't load is one failure, not two (#1551).
  const [alertsFit, setAlertsFit] = useState(false);
  const short = useShort();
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
  const { serverUrl, fetch, token, platform, storage, now } = props;
  // A best ball league with no pickups and no trades is never sent anything.
  const push = knownPlay(props) === "settled" ? undefined : props.push;
  const username = chosenLeague(storage, platform)?.username ?? null;
  const weeks = weeksLink(whole && platform !== "yahoo", props.onOpenTab);
  // Under the lineup on a phone; in the right column beside it on a laptop.
  const under = (
    <>
      {alertsFit && weeks}
      {push && alertsFit && (
        <div class="otl-under" hidden={both?.shown === true}>
          <PhoneAlerts
            serverUrl={serverUrl}
            fetch={fetch}
            token={token}
            browser={push}
            platform={platform}
            leagueId={leagueId}
            username={username}
          />
        </div>
      )}
    </>
  );
  return (
    <ChanceContext.Provider value={{ storage, platform, leagueId, username }}>
      <div class="otl-lineup">
        <Lineup
          ahead={under}
          serverUrl={serverUrl}
          fetch={fetch}
          token={token}
          platform={platform}
          leagueId={leagueId}
          username={username}
          storage={props.storage}
          now={now}
          onOpenTab={props.onOpenTab}
          onSettled={(gone, failed) => setAlertsFit(!gone && !failed)}
          {...(push ? { alertsLink: true } : {})}
        />
        {short && under}
      </div>
    </ChanceContext.Provider>
  );
}

/** "Weeks ahead", where the whole page is here to open it. */
function weeksLink(fits: boolean, open: TabProps["onOpenTab"]): JSX.Element | undefined {
  if (!fits || open === undefined) return undefined;
  return (
    <p class="otl-weeks-ahead">
      <button type="button" class="otl-weeks-link" onClick={() => open("weeks-ahead")}>
        Weeks ahead
      </button>
    </p>
  );
}

/** The tab, called by its button's part of the page (later-tabs.tsx). */
export const lineupPage: LeagueTab["panel"] = (props) => (
  <PicturesFrom platform={props.platform}>
    <LineupPanel {...props} />
  </PicturesFrom>
);
