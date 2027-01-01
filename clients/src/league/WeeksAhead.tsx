/**
 * The "Weeks ahead" page (issue #1978): every week left after this one as a tile (issue #2745),
 * with who is on a bye, which spots nobody can fill and the best lineup (docs/WAIVERS.md, "Weeks ahead").
 */
import { Fragment, type JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AheadSeat, AheadWeek, WaiverPlayer, WeeksAheadAnswer } from "../core/api.gen";
import { Tap, TapName } from "../player/Tap";
import { Empty } from "../site/Empty";
import { Problem } from "../site/Problem";
import { PlayerMeta } from "../ui/PlayerMeta";
import { knownNoMoves } from "./kind";
import { usernameFor, type LeagueFetch, type Platform } from "./load";
import { Loading } from "./Loading";
import { meta } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { PicturesFrom } from "./pics";
import { loadRules } from "./rules-load";
import { SlotName } from "./slot-name";
import { Stale } from "./Stale";
import type { LeagueTab, TabProps } from "./types";
import { loadWeeksAhead, type LoadedWeeks } from "./weeks-ahead-load";
import {
  openTags,
  playoffFrom,
  thinWeeks,
  underUsual,
  usualWeek,
  weeksSentence,
  weekSunday,
} from "./weeks-ahead-words";
import { WHY_WEEKS_AHEAD } from "../site/why-differ";

export const BYES_UNKNOWN = "Byes aren't known right now, so none are shown.";
export const USUAL_GAME =
  "Later weeks are each player's usual game, with byes and injuries counted.";

interface PageProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | undefined;
  readonly now: () => number;
  /** Opens the Waivers tab; absent where there are no pickups. */
  readonly toWaivers: (() => void) | undefined;
}

function Seat({ seat }: { readonly seat: AheadSeat }): JSX.Element {
  return (
    <li class="ot-taps">
      <span class="otl-wk-slot">
        <SlotName slot={seat.slot} />
      </span>
      <Tap player={seat.player} />
      <span class="otl-wk-who">
        <span>
          <TapName player={seat.player} beside />
        </span>
        <PlayerMeta player={seat.player} />
      </span>
      <b>{seat.points.toFixed(1)}</b>
    </li>
  );
}

function Byes({ byes }: { readonly byes: readonly WaiverPlayer[] }): JSX.Element | null {
  if (byes.length === 0) return null;
  return (
    <div class="otl-wk-byes">
      <span>On a bye</span>
      <ul>
        {byes.map((player) => (
          <li key={player.playerId} class="ot-taps">
            <Tap player={player} />
            <span class="otl-wk-who">
              <span>{player.name}</span>
              <span class="otl-wk-pos">{player.position}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

interface TileProps {
  readonly week: AheadWeek;
  readonly date: string;
  readonly under: string | null;
  readonly thin: boolean;
  readonly playoffs: boolean;
  readonly open: boolean;
  /** Nothing to tell of: on a phone it folds into its run's one line. */
  readonly folded: boolean;
  readonly onPress: () => void;
  readonly toWaivers: (() => void) | undefined;
}

const Mark = (): JSX.Element => <span class="otl-wk-mark">Playoffs</span>;

function Tile(props: TileProps): JSX.Element {
  const { week, toWaivers } = props;
  const classes = ["otl-wk-tile", props.thin && "otl-wk-thin", props.folded && "otl-wk-folded"];
  return (
    <li class={classes.filter(Boolean).join(" ")}>
      {/* Its ::after covers the tile; the people and Waivers stand above that. */}
      <button
        type="button"
        class="otl-wk-press ot-cover"
        aria-expanded={props.open}
        onClick={props.onPress}
      >
        <span class="otl-wk-head">
          <strong>Week {week.week}</strong> <span class="otl-wk-date">{props.date}</span>
        </span>{" "}
        <span class="otl-wk-points">
          {week.points.toFixed(1)} <span class="ot-sr">points</span>
        </span>
        {props.under !== null && <span class="otl-wk-under"> {props.under}</span>}
        {props.playoffs && <Mark />}
        {props.thin && <span class="ot-sr">, your thinnest</span>}
      </button>
      <Byes byes={week.byes} />
      {week.open.length > 0 && (
        <p class="otl-wk-spots">
          {openTags(week.open).map((tag) => (
            <span key={tag} class="otl-wk-open">
              {tag}
            </span>
          ))}
        </p>
      )}
      {week.open.length > 0 && toWaivers !== undefined && (
        <button type="button" class="otl-wk-go" onClick={toWaivers}>
          Look on Waivers
          <span class="ot-sr"> for week {week.week}</span>
        </button>
      )}
    </li>
  );
}

function Lineup({ week }: { readonly week: AheadWeek }): JSX.Element {
  return (
    <li class="otl-wk-lineup">
      <h3>Week {week.week} best lineup</h3>
      <ul class="otl-wk-seats" aria-label={`Week ${week.week} best lineup`}>
        {week.lineup.map((seat) => (
          <Seat key={seat.player.playerId} seat={seat} />
        ))}
      </ul>
    </li>
  );
}

/** Weeks in a row with nothing to tell of, none or all of them playoff weeks. */
function quietRuns(
  weeks: readonly AheadWeek[],
  quiet: (week: AheadWeek) => boolean,
  playoffs: (week: AheadWeek) => boolean,
): ReadonlyMap<number, readonly AheadWeek[]> {
  const runs = new Map<number, AheadWeek[]>();
  let run: AheadWeek[] = [];
  for (const week of weeks) {
    if (!quiet(week)) {
      run = [];
      continue;
    }
    const before = run.at(-1);
    if (before === undefined || playoffs(before) !== playoffs(week)) run = [];
    run.push(week);
    runs.set(week.week, run);
  }
  return runs;
}

const runWords = (run: readonly AheadWeek[]): string =>
  run.length === 1
    ? `Week ${run[0]?.week}: everybody plays`
    : `Weeks ${run[0]?.week} to ${run.at(-1)?.week}: everybody plays`;

const flipped = (set: ReadonlySet<number>, one: number): ReadonlySet<number> =>
  new Set(set.has(one) ? [...set].filter((n) => n !== one) : [...set, one]);

function Tiles(props: {
  readonly ahead: WeeksAheadAnswer;
  readonly now: number;
  readonly playoffStart: number | null;
  readonly toWaivers: (() => void) | undefined;
}): JSX.Element {
  const { ahead, now, playoffStart, toWaivers } = props;
  const [opened, setOpened] = useState<number | null>(null);
  const [unfolded, setUnfolded] = useState<ReadonlySet<number>>(new Set());
  const usual = usualWeek(ahead.weeks);
  const thin = thinWeeks(ahead.weeks, ahead.byesKnown);
  const playoffs = (week: AheadWeek): boolean => playoffStart !== null && week.week >= playoffStart;
  const quiet = (week: AheadWeek): boolean =>
    ahead.byesKnown &&
    week.byes.length === 0 &&
    week.open.length === 0 &&
    underUsual(week.points, usual) === null;
  const runs = quietRuns(ahead.weeks, quiet, playoffs);
  return (
    <ul class="otl-wk-list">
      {ahead.weeks.map((week) => {
        const run = runs.get(week.week);
        const start = run?.[0]?.week;
        const folded = start !== undefined && !unfolded.has(start);
        return (
          <Fragment key={week.week}>
            {start === week.week && (
              <li class="otl-wk-run">
                <button
                  type="button"
                  aria-expanded={!folded}
                  onClick={() => setUnfolded(flipped(unfolded, start))}
                >
                  {runWords(run ?? [])}
                  {playoffs(week) && <Mark />}
                </button>
              </li>
            )}
            <Tile
              week={week}
              date={weekSunday(week.week, now)}
              under={underUsual(week.points, usual)}
              thin={thin.includes(week)}
              playoffs={playoffs(week)}
              open={opened === week.week}
              folded={folded}
              onPress={() => setOpened(opened === week.week ? null : week.week)}
              toWaivers={toWaivers}
            />
            {opened === week.week && <Lineup week={week} />}
          </Fragment>
        );
      })}
    </ul>
  );
}

export function WeeksView(props: {
  readonly ahead: WeeksAheadAnswer;
  /** The time now, for each week's date. */
  readonly now: number;
  /** The first playoff week; `null` while unknown. */
  readonly playoffStart?: number | null;
  readonly toWaivers: (() => void) | undefined;
}): JSX.Element {
  const { ahead } = props;
  if (ahead.out !== null) {
    return (
      <Empty heading="No weeks to plan" headingId="otl-wk-none">
        {ahead.out}
      </Empty>
    );
  }
  if (ahead.weeks.length === 0) {
    return (
      <Empty heading="No weeks to plan" headingId="otl-wk-none">
        There's nothing to show after this week.
      </Empty>
    );
  }
  return (
    <section class="ots-card" aria-label={meta("weeks").label}>
      <h2 class="otl-wk-answer" data-page-heading>
        {weeksSentence(ahead.weeks, ahead.byesKnown)}
      </h2>
      {!ahead.byesKnown && <p class="otl-note">{BYES_UNKNOWN}</p>}
      <Tiles
        ahead={ahead}
        now={props.now}
        playoffStart={props.playoffStart ?? null}
        toWaivers={props.toWaivers}
      />
      <p class="otl-note">
        {USUAL_GAME} {WHY_WEEKS_AHEAD}
      </p>
    </section>
  );
}

/** The first playoff week from the league's rules, asked once the weeks are here. A league
 * whose rules can't be read has no mark; the page stands without it. */
function usePlayoffStart(props: PageProps, ready: boolean): number | null {
  const { serverUrl, fetch, token, platform, leagueId } = props;
  const [start, setStart] = useState<number | null>(null);
  useEffect(() => {
    let live = true;
    setStart(null);
    if (ready) {
      void loadRules(fetch, serverUrl, token, platform, leagueId).then((result) => {
        if (live && result.kind === "ok") setStart(playoffFrom(result.rules));
      });
    }
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, ready]);
  return start;
}

function WeeksAhead(props: PageProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, username } = props;
  const [loaded, setLoaded] = useState<LoadedWeeks | null>(null);
  const [attempt, setAttempt] = useState(0);
  const playoffStart = usePlayoffStart(props, loaded?.kind === "ok");
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadWeeksAhead(fetch, serverUrl, token, platform, leagueId, username).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, attempt]);
  const again = (): void => setAttempt((n) => n + 1);
  if (loaded === null) return <Loading shape="rows">Looking at the weeks to come…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") {
    return (
      <Stale message={loaded.message} leagueId={leagueId} over={loaded.over} onAgain={again} />
    );
  }
  if (loaded.kind !== "ok") {
    return <Problem page what="the weeks ahead" message={loaded.message} onRetry={again} />;
  }
  return (
    <WeeksView
      ahead={loaded.ahead}
      now={props.now()}
      playoffStart={playoffStart}
      toWaivers={props.toWaivers}
    />
  );
}

function WeeksPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return <NoLeague {...props} leagueId={leagueId} />;
  }
  const { onOpenTab } = props;
  const pickups = !knownNoMoves(props).pickups;
  return (
    <PicturesFrom platform={props.platform}>
      <WeeksAhead
        serverUrl={props.serverUrl}
        fetch={props.fetch}
        token={props.token}
        platform={props.platform}
        leagueId={leagueId}
        username={usernameFor(props.storage, leagueId)}
        now={props.now}
        toWaivers={pickups && onOpenTab !== undefined ? () => onOpenTab("waivers") : undefined}
      />
    </PicturesFrom>
  );
}

export const weeksTab: LeagueTab = {
  ...meta("weeks"),
  panel: (props) => <WeeksPanel {...props} />,
};
