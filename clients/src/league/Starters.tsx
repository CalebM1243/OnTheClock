/**
 * "Your starters" on This week: the lineup as it is set, with a ring on each one to take out
 * and a dashed circle for an empty slot. A phone shows one face a starter, with
 * his last name under it once there are points; with two columns
 * each is a row with his name, game and points (#2952). The lineup's full table is
 * the Lineup tab's; this card opens it. Nothing here is new advice.
 */
import type { JSX } from "preact";
import { Tap, TapName, useOpens } from "../player/Tap";

import type { LineupOut, LineupPlayerOut } from "../core/api.gen";
import { statusWords } from "../core/injury-status";
import { lastName } from "../core/short-name";
import { Icon } from "../site/Icon";
import { RISE, useMove } from "../ui/motion";
import { StatusTag } from "../ui/StatusTag";
import { shownPoints } from "./counted";
import { stageOf } from "./matchup-words";
import { clockLine } from "./clock-line";
import { Gain, useGain } from "./gain";
import { type Drive, driveOf, NEAR_WORDS } from "./goal-line";
import { onHisBye, ratedSeats, satOut, seatStage, seatWhen } from "./seat-game";

/** One slot of the set lineup. */
export interface Starter {
  /** Null: the slot is empty. */
  readonly player: LineupPlayerOut | null;
  /** To be taken out (or the empty slot to be filled). */
  readonly change: boolean;
}

/** The set lineup as the server read it (#1680): only who is in an advised change, or can't
 * score, is marked. A swap too small to advise shows whom I set, unmarked. */
function asSet(lineup: LineupOut, seats: NonNullable<LineupOut["setSeats"]>): Starter[] {
  const out = new Set(
    [...lineup.changes.map((swap) => swap.sit), ...lineup.holes.map((hole) => hole.player)].map(
      (player) => player?.playerId,
    ),
  );
  const empty = lineup.holes.filter((hole) => hole.player === null).map((hole) => hole.slot);
  return ratedSeats(seats).flatMap(({ slot, player }): Starter[] => {
    if (player !== null) return [{ player, change: out.has(player.playerId) }];
    return empty.includes(slot) ? [{ player: null, change: true }] : [];
  });
}

/** The set lineup, in the order of its seats. Without `setSeats` it is the best lineup, or it
 * wasn't sent, or the answer is an older one: then each change is undone. A defender, or a
 * slot with nobody in the best lineup and no hole, is left out. */
export function setStarters(lineup: LineupOut): Starter[] {
  if (lineup.setSeats !== undefined) return asSet(lineup, lineup.setSeats);
  const swaps = [...lineup.changes, ...lineup.holes.flatMap((h) => (h.fix ? [h.fix] : []))];
  const inPlaceOf = new Map(
    swaps.flatMap((swap) => (swap.start ? [[swap.start.playerId, swap.sit] as const] : [])),
  );
  const unfilled = lineup.holes.filter((hole) => hole.fix === null);
  const rated = ratedSeats(lineup.best);
  // A defender who can't play has a hole of his own, and may stand in the best lineup too.
  const stuck = new Set(unfilled.flatMap((hole) => (hole.player ? [hole.player.playerId] : [])));
  return lineup.best.flatMap((seat): Starter[] => {
    const { slot, player } = seat;
    if (player === null) {
      const i = unfilled.findIndex((hole) => hole.slot === slot);
      if (i < 0) return [];
      const [hole] = unfilled.splice(i, 1);
      return [{ player: hole?.player ?? null, change: true }];
    }
    if (!rated.includes(seat)) return [];
    const set = inPlaceOf.get(player.playerId);
    if (set !== undefined) return [{ player: set, change: true }];
    return [{ player, change: stuck.has(player.playerId) }];
  });
}

/** Before games: how many to change and what the best lineup scores, or that all is set.
 * A swap too small to advise marks no face, so then the best possible is said. */
function beforeLine(lineup: LineupOut): string {
  const best = lineup.pointsBest.toFixed(1);
  // In best ball nobody sets one.
  if (!lineup.startersKnown || lineup.bestBall === true) return `Best lineup ${best}`;
  const change = setStarters(lineup).filter((starter) => starter.change).length;
  if (change > 0) return `${change} to change. Best lineup: ${best} points`;
  return lineup.pointsSet.toFixed(1) === best || lineup.pointsSet > lineup.pointsBest
    ? `All set: ${best} points`
    : `Lineup set. Best possible: ${best} points`;
}

/** The line under the faces. Before games: see `beforeLine`. Once one has started, the counts
 * are over the best lineup, as "of yours left" on the matchup card is. `current` is false for an
 * older read, which can't say who plays. */
export function startersLine(lineup: LineupOut, current: boolean): string {
  // A defender on a bye has no game, now or later: none of the counts holds him.
  const byes = new Set(
    lineup.holes.flatMap((h) => (h.reason === "on a bye" && h.player ? [h.player.playerId] : [])),
  );
  const players = ratedSeats(lineup.best).flatMap(({ player }) =>
    player === null || (player.unrated === true && byes.has(player.playerId)) ? [] : [player],
  );
  const stages = players.map(seatStage);
  const count = (stage: ReturnType<typeof seatStage>): number =>
    stages.filter((s) => s === stage).length;
  const toCome = count("before");
  if (toCome === stages.length) return beforeLine(lineup);
  // "locked" has started with no points in, so playing and done can't be told apart.
  const parts: [number, string][] =
    current && count("locked") === 0
      ? [
          [count("playing"), "playing"],
          [count("done"), "done"],
          [toCome, "to come"],
        ]
      : [
          [stages.length - toCome, "started"],
          [toCome, "to come"],
        ];
  return parts
    .filter(([n]) => n > 0)
    .map(([n, words]) => `${n} ${words}`)
    .join(", ");
}

/** Injury tags that mean he isn't playing: with no points, the tag says more than "0.0". */
const NOT_PLAYING = ["IR", "PUP", "Out", "Suspended"];

/** What stands under a face once games are on: his points, and where he is in his week. */
export interface FaceScore {
  /** Null: an injury tag (or nothing) stands in its place. */
  readonly points: number | null;
  /** Real points so far; otherwise what he is projected for. */
  readonly scored: boolean;
  readonly tag: string | null;
  readonly when: string;
  /** His game is on now, as of a read that can say so. */
  readonly live: boolean;
}

/** The line under his points. The real game's clock stands in place of "playing", the
 * whole score being too wide here. */
function underPoints(
  player: LineupPlayerOut,
  current: boolean,
  when: string,
): Pick<FaceScore, "when" | "live"> {
  const stage = seatStage(player);
  const clock =
    when === "bye" || when === "started" || satOut(player)
      ? null
      : clockLine(player.team, player.game, stage, current);
  if (clock !== null) return { when: clock.time, live: clock.live };
  return { when, live: current && stage === "playing" };
}

/** The same figures the Lineup tab shows for him. `current` as in `startersLine`. */
export function faceScore(player: LineupPlayerOut, current: boolean): FaceScore {
  const stage = seatStage(player);
  const scored = typeof player.scored === "number";
  const tag = statusWords(player.injury)?.tag ?? null;
  const out = tag !== null && NOT_PLAYING.includes(tag) && !player.scored;
  // No kickoff alone may only mean that the schedule is not in.
  const bye = onHisBye(player);
  // "Sun 3:05": the column is narrow, and games are not at 3 AM. A morning game (one played
  // in Europe) says AM, or 8:30 would read as the evening.
  const time = seatWhen(player, current).replace(/ PM$/, "");
  const when = bye ? "bye" : stage !== "before" && !current ? "started" : time;
  return {
    points: out || bye ? null : (player.scored ?? shownPoints(player)),
    scored,
    tag: out ? player.injury : null,
    ...underPoints(player, current, when),
  };
}

/** Under his points: what he has just scored, else where he is in his game. A face is too
 * narrow for all of "near the goal line". */
function When(props: {
  readonly score: FaceScore;
  readonly gain: number | null;
  readonly drive: Drive | undefined;
}): JSX.Element {
  const { gain, score } = props;
  if (gain !== null) return <Gain by={gain} class="otl-face-when" />;
  if (props.drive === "near")
    return (
      <span class="otl-face-when" data-near="">
        <span aria-hidden="true">goal line</span>
        <span class="ot-sr">{NEAR_WORDS}</span>
      </span>
    );
  return (
    <span class="otl-face-when" data-live={score.live}>
      {score.when}
    </span>
  );
}

function Score(props: {
  readonly score: FaceScore;
  readonly playerId: string;
  readonly drive: Drive | undefined;
}): JSX.Element {
  const { points, scored, tag } = props.score;
  // What he has just scored stands where his game's clock does, for a few seconds.
  const gain = useGain(props.playerId);
  // New points rise into place; they never count up.
  const figure = useMove<HTMLSpanElement>(points, RISE);
  return (
    <span class="otl-face-score">
      {tag !== null && <StatusTag status={tag} />}
      {points !== null && (
        <span
          ref={figure}
          class="otl-face-pts"
          data-scored={scored}
          data-gain={gain === null ? undefined : gain > 0}
        >
          {!scored && <span class="ot-sr">projected </span>}
          {points.toFixed(1)}
          {scored && <span class="ot-sr"> so far</span>}
        </span>
      )}
      <When score={props.score} gain={gain} drive={props.drive} />
    </span>
  );
}

function Face(props: {
  readonly starter: Starter;
  /** Null before the week's first kickoff: faces only. */
  readonly score: FaceScore | null;
}): JSX.Element {
  const { score } = props;
  const { player, change } = props.starter;
  const opens = useOpens(player?.playerId ?? "");
  if (player === null)
    return (
      <li data-change={change}>
        <span class="otl-nobody" aria-hidden="true" />
        <span class="ot-sr">Empty slot</span>
      </li>
    );
  // A button's label already says his name: only what to do with him is added then.
  const said = [
    opens ? "" : player.name,
    change ? `${opens ? `${player.name} ` : ""}to change` : "",
  ]
    .filter(Boolean)
    .join(", ");
  const drive = driveOf(player.drive);
  return (
    <li data-change={change} data-drive={drive}>
      <Tap player={player} alone />
      {said !== "" && <span class="ot-sr">{said}</span>}
      {drive === "ball" && <span class="ot-sr">has the ball</span>}
      {/* The face's own button says his whole name. */}
      {score !== null && (
        <span class="otl-face-name" aria-hidden="true">
          {lastName(player)}
        </span>
      )}
      {score !== null && <Score score={score} playerId={player.playerId} drive={drive} />}
    </li>
  );
}

/** A starter by name: who he is, his game, and the points expected of him or scored. */
function Row(props: { readonly starter: Starter; readonly score: FaceScore | null }): JSX.Element {
  const { score } = props;
  const { player, change } = props.starter;
  if (player === null || score === null)
    return (
      <li data-change={change}>
        <span class="otl-nobody" aria-hidden="true" />
        <span class="otl-named-words">Empty slot</span>
      </li>
    );
  return <NamedRow player={player} change={change} score={score} />;
}

function NamedRow(props: {
  readonly player: LineupPlayerOut;
  readonly change: boolean;
  readonly score: FaceScore;
}): JSX.Element {
  const { player, change, score } = props;
  const drive = driveOf(player.drive);
  const gain = useGain(player.playerId);
  const figure = useMove<HTMLSpanElement>(score.points, RISE);
  return (
    <li data-change={change} data-drive={drive}>
      <Tap player={player} alone />
      <span class="otl-named-words">
        <strong>
          <TapName player={player} beside />
        </strong>
        <span class="otl-named-meta">
          {[player.position, player.team].filter(Boolean).join(" · ")}{" "}
          <When score={score} gain={gain} drive={drive} />
        </span>
      </span>
      {change && <span class="ot-sr">to change</span>}
      {drive === "ball" && <span class="ot-sr">has the ball</span>}
      {score.tag !== null && <StatusTag status={score.tag} />}
      {score.points !== null && (
        <span
          ref={figure}
          class="otl-face-pts"
          data-scored={score.scored}
          data-gain={gain === null ? undefined : gain > 0}
        >
          {!score.scored && <span class="ot-sr">projected </span>}
          {score.points.toFixed(1)}
          {score.scored && <span class="ot-sr"> so far</span>}
        </span>
      )}
    </li>
  );
}

function titleOf(lineup: LineupOut): string {
  if (lineup.bestBall === true) return "What counts this week";
  return lineup.startersKnown ? "Your starters" : "Best lineup";
}

function Faces(props: {
  readonly starters: readonly Starter[];
  readonly gameDay: boolean;
  readonly current: boolean;
}): JSX.Element {
  const { starters, gameDay, current } = props;
  return (
    <ul
      class="otl-faces"
      style={{ "--all": starters.length, "--half": Math.ceil(starters.length / 2) }}
    >
      {starters.map((starter, i) => (
        <Face
          key={`${starter.player?.playerId ?? "empty"}-${i}`}
          starter={starter}
          score={gameDay && starter.player !== null ? faceScore(starter.player, current) : null}
        />
      ))}
    </ul>
  );
}

export function Starters(props: {
  readonly lineup: LineupOut;
  /** The last visit's answer: its games may have moved on. */
  readonly kept: boolean;
  readonly onOpen: () => void;
  /** Named rows, where the page has two columns; otherwise faces. */
  readonly rows?: boolean;
}): JSX.Element {
  const { lineup } = props;
  // Without the set lineup the faces are the best lineup, and are named that.
  const title = titleOf(lineup);
  const current = !props.kept && stageOf(lineup) !== "read";
  const line = startersLine(lineup, current);
  const starters = setStarters(lineup);
  const gameDay = lineup.best.some(
    ({ player }) => player !== null && seatStage(player) !== "before",
  );
  return (
    <section
      class="ots-card otl-starters"
      data-scores={gameDay}
      aria-labelledby="otl-starters-title"
    >
      {/* The whole card opens Lineup and each face its player: buttons side by side, the
          card's own stretched under the others. */}
      <button
        type="button"
        class="otl-starters-go"
        aria-label={`${title}: ${line}. Open Lineup`}
        onClick={props.onOpen}
      />
      <div class="otl-starters-head">
        <h2 id="otl-starters-title">{title}</h2>
        <Icon name="chevron-right" />
      </div>
      {props.rows === true ? (
        <ul class="otl-named">
          {starters.map((starter, i) => (
            <Row
              key={`${starter.player?.playerId ?? "empty"}-${i}`}
              starter={starter}
              score={starter.player === null ? null : faceScore(starter.player, current)}
            />
          ))}
        </ul>
      ) : (
        <Faces starters={starters} gameDay={gameDay} current={current} />
      )}
      <p class="otl-starters-line">{line}</p>
    </section>
  );
}
