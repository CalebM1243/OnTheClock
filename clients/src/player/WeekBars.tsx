/**
 * A player's season as one thin bar a week: filled for the points he scored, outlined for
 * the weeks ahead. Touch, point at or move over a week with the arrow keys to read it in the
 * line above, with what he did in that game under it (his catches, yards and share of the
 * snaps, as the server words them). The same numbers stand in a list for a screen reader. The points stand over
 * each bar and the week's opponent under it; a long season scrolls sideways, opened at now.
 */
import type { JSX } from "preact";
import { useLayoutEffect, useRef, useState } from "preact/hooks";

import type { PlayerView } from "../core/api.gen";
import { injuryView } from "../core/injury";
import { teamBar } from "../ui/team-colors";

export interface Week {
  readonly week: number;
  /** `null`: no points that week. */
  readonly points: number | null;
  readonly bye: boolean;
  /** Still to come: `points` is what is expected. */
  readonly ahead: boolean;
  /** His game has started and `points` is not final (`null`: not known yet). */
  readonly live?: boolean;
  /** Who his team plays, "vs KC" at home or "@ BUF" away; not there when not known. */
  readonly against?: string;
  /** What he did in a game behind us: "6 rec (8 tgt), 94 yds, 1 TD". */
  readonly line?: string;
}

export interface Now {
  /** `null`: nobody has told us. */
  readonly points: number | null;
  /** `points` is his final score. */
  readonly final: boolean;
}

/** What he has in this week's game, once it has started; before that, null. */
export function nowOf(view: PlayerView): Now | null {
  const game = view.matchup;
  if (view.ahead === null || game === null || !game.started) return null;
  const { week } = view.ahead;
  if (game.scored !== null && game.scored !== undefined)
    return { points: game.scored, final: game.over && game.scoredAt === null };
  // A player nobody has: his points come with the week's own row, after the game.
  const row = view.games.find((g) => g.week === week)?.points ?? null;
  return { points: row, final: game.over && row !== null };
}

/** Ruled out before his game and nothing scored in it: the week stays empty. */
export function satOut(view: PlayerView, now: Now | null): boolean {
  const injury = injuryView(view.ahead?.player.injury);
  return injury !== null && !injury.quiet && (now?.points ?? 0) === 0;
}

/** Every week known, oldest first: the ones played, then the ones ahead. */
export function weeksOf(view: PlayerView): Week[] {
  const game = nowOf(view);
  // Not there in an answer from an older server.
  const against: PlayerView["opponents"] | undefined = view.opponents;
  const weeks = playedAndAhead(view).map((w) => {
    const other = w.bye ? undefined : against?.[w.week];
    return other === undefined ? w : { ...w, against: other };
  });
  if (game === null || satOut(view, game)) return weeks;
  return weeks.map((w) =>
    w.week === view.ahead?.week
      ? { ...w, points: game.points, ahead: false, live: !game.final }
      : w,
  );
}

function playedAndAhead(view: PlayerView): Week[] {
  const now = view.ahead?.week ?? null;
  const played = view.games
    // This week's own row is there before his game too: until he has points, it is ahead.
    .filter((g) => now === null || g.week < now || g.points !== null)
    .map((g) => ({ ...g, ahead: false }));
  const last = played.at(-1)?.week ?? 0;
  const ahead = (view.ahead?.weeks ?? [])
    .filter((w) => w.week > last)
    .map((w) => {
      const bye = w.week === view.byeWeek;
      return { week: w.week, points: bye ? null : w.points, bye, ahead: true };
    });
  return [...played, ...ahead];
}

/** A week in words, with whom his team played: "11.4 points at KC". */
export function weekWords(week: Week): string {
  const other = week.against?.replace("@", "at");
  return [scoreWords(week), other].filter((part) => part !== undefined).join(" ");
}

function scoreWords(week: Week): string {
  if (week.bye) return "bye week";
  if (week.live === true)
    return week.points === null ? "no score yet" : `${week.points.toFixed(1)} so far`;
  if (week.points === null) return "didn't play";
  return `${week.points.toFixed(1)}${week.ahead ? " expected" : " points"}`;
}

/** What the line says before a week is picked: his best one so far. */
function bestOf(weeks: readonly Week[]): Week | null {
  const played = weeks.filter((w) => !w.ahead && w.live !== true && w.points !== null);
  return played.reduce<Week | null>(
    (best, w) => (best === null || (w.points ?? 0) > (best.points ?? 0) ? w : best),
    null,
  );
}

function Column(props: {
  readonly week: Week;
  readonly top: number;
  readonly picked: boolean;
}): JSX.Element {
  const { week, top, picked } = props;
  // Nothing expected (ruled out) is a dash too: an outline with no height is only a line.
  const none = week.points === null || (week.ahead && week.points === 0);
  const height = none ? 0 : Math.max(2, (Math.max(0, week.points ?? 0) / top) * 100);
  return (
    <span class="otv-col" data-ahead={week.ahead} data-live={week.live} data-picked={picked}>
      <span class="otv-plot">
        {none ? (
          !week.bye && <i class="otv-none" />
        ) : (
          <>
            <b class="otv-pts">{week.points?.toFixed(1)}</b>
            <i class="otv-bar" style={{ height: `${height}%` }} />
          </>
        )}
      </span>
      <span class="otv-wk">{week.week}</span>
      <span class="otv-vs">
        {week.bye ? "bye" : week.against?.replace(/^vs /, "").replace("@ ", "@")}
      </span>
    </span>
  );
}

function step(key: string, at: number, count: number): number | null {
  if (key === "ArrowRight") return Math.min(count - 1, at + 1);
  if (key === "ArrowLeft") return Math.max(0, at === -1 ? count - 1 : at - 1);
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  return null;
}

/** As many weeks as fit a phone side by side; more scroll sideways. */
const FIT = 8;
/** How many played weeks stay in view before this one when it opens. */
const BEFORE = 3;

/** Opens a long season at the week that is on, and keeps the week being read in view. */
function useScroll(weeks: readonly Week[]) {
  const box = useRef<HTMLDivElement>(null);
  const open = (at: number): void => {
    const cols = box.current?.querySelectorAll<HTMLElement>(".otv-col");
    const first = cols?.[Math.max(0, at - BEFORE)];
    if (box.current && first && cols?.[0])
      box.current.scrollLeft = first.offsetLeft - cols[0].offsetLeft;
  };
  useLayoutEffect(() => {
    const now = weeks.findIndex((w) => w.ahead || w.live === true);
    open(now === -1 ? weeks.length - 1 : now);
  }, []);
  const reveal = (at: number): void => {
    const col = box.current?.querySelectorAll<HTMLElement>(".otv-col")[at];
    col?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  };
  return { box, reveal };
}

/** The heading, the week being read beside it, and under them what he did in that game. */
function Head(props: {
  readonly weeks: readonly Week[];
  readonly shown: Week | undefined;
}): JSX.Element {
  const { weeks, shown } = props;
  const best = bestOf(weeks);
  // Before a week is picked, the line under the heading is his best week's.
  const did = (shown ?? best)?.line;
  return (
    <>
      <div class="otv-chart-head">
        <h3 id="otv-weeks">Points each week</h3>
        <p class="otv-read" role="status">
          {shown !== undefined ? (
            <>
              Week {shown.week}: <strong>{weekWords(shown)}</strong>
            </>
          ) : (
            best !== null && (
              <>
                Best: <strong>{best.points?.toFixed(1)}</strong> in week {best.week}
              </>
            )
          )}
        </p>
      </div>
      {weeks.some((w) => w.line !== undefined) && (
        <p class="otv-did" aria-hidden="true">
          {did}
        </p>
      )}
    </>
  );
}

export function WeekBars(props: {
  readonly weeks: readonly Week[];
  /** His club, for the color of the weeks he played. */
  readonly team: string | null;
}): JSX.Element {
  const { weeks } = props;
  const [picked, setPicked] = useState(-1);
  const { box, reveal } = useScroll(weeks);
  const club = teamBar(props.team);
  const top = Math.max(10, ...weeks.map((w) => w.points ?? 0));
  const shown = weeks[picked];
  const pickAt = (event: { clientX: number; currentTarget: HTMLElement }): void => {
    const all = event.currentTarget.querySelector(".otv-cols")?.getBoundingClientRect();
    if (all === undefined || all.width === 0) return;
    const at = Math.floor(((event.clientX - all.left) / all.width) * weeks.length);
    setPicked(Math.min(weeks.length - 1, Math.max(0, at)));
  };
  return (
    <div class="otv-chart" style={{ "--club": club.fill, "--lift": `${club.lift}%` }}>
      <Head weeks={weeks} shown={shown} />
      <div
        ref={box}
        class="otv-bars"
        data-long={weeks.length > FIT}
        role="group"
        aria-labelledby="otv-weeks"
        aria-describedby="otv-keys"
        tabIndex={0}
        onPointerMove={pickAt}
        onPointerDown={pickAt}
        onKeyDown={(e) => {
          const next = step(e.key, picked, weeks.length);
          if (next === null) return;
          e.preventDefault();
          setPicked(next);
          reveal(next);
        }}
      >
        <span class="ot-sr" id="otv-keys">
          Left and right arrows read each week.
        </span>
        <span class="otv-cols" aria-hidden="true">
          {weeks.map((week, i) => (
            <Column key={week.week} week={week} top={top} picked={i === picked} />
          ))}
        </span>
      </div>
      {weeks.some((w) => w.ahead) && weeks.some((w) => !w.ahead) && (
        <p class="otv-key" aria-hidden="true">
          <i /> Scored <i data-ahead="true" /> Expected
        </p>
      )}
      <ul class="ot-sr">
        {weeks.map((week) => (
          <li key={week.week}>
            Week {week.week}: {weekWords(week)}
            {week.line !== undefined && `. ${week.line}`}
          </li>
        ))}
      </ul>
    </div>
  );
}
