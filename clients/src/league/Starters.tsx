/**
 * "Your starters" on This week: the lineup as it is set, one face a starter, with a ring
 * on each one to take out and a dashed circle for an empty slot. The lineup's full table is
 * the Lineup tab's; this card opens it. Nothing here is new advice.
 */
import type { JSX } from "preact";

import type { LineupOut, LineupPlayerOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { stageOf } from "./MatchupCard";
import { Pic } from "./pics";
import { ratedSeats, seatStage } from "./seat-game";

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
    return set === undefined ? [{ player, change: false }] : [{ player: set, change: true }];
  });
}

/** The line under the faces. Before games: how many are set and what the best lineup
 * scores. Once one has started, the counts are over the best lineup, as "of yours left" on
 * the matchup card is. `current` is false for an older read, which can't say who plays. */
export function startersLine(lineup: LineupOut, current: boolean): string {
  const players = ratedSeats(lineup.best).flatMap(({ player }) =>
    player === null ? [] : [player],
  );
  const stages = players.map(seatStage);
  const count = (stage: ReturnType<typeof seatStage>): number =>
    stages.filter((s) => s === stage).length;
  const toCome = count("before");
  if (toCome === stages.length) {
    const best = `best lineup ${lineup.pointsBest.toFixed(1)}`;
    if (!lineup.startersKnown) return `B${best.slice(1)}`;
    const set = setStarters(lineup).filter((s) => s.player !== null).length;
    return `${set} set, ${best}`;
  }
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

function Face(props: { readonly starter: Starter }): JSX.Element {
  const { player, change } = props.starter;
  if (player === null)
    return (
      <li data-change={change}>
        <span class="otl-nobody" aria-hidden="true" />
        <span class="ot-sr">Empty slot</span>
      </li>
    );
  return (
    <li data-change={change}>
      <Pic player={player} />
      <span class="ot-sr">{change ? `${player.name}, to change` : player.name}</span>
    </li>
  );
}

export function Starters(props: {
  readonly lineup: LineupOut;
  readonly onOpen: () => void;
}): JSX.Element {
  const { lineup } = props;
  // Without the set lineup the faces are the best lineup, and are named that.
  const title = lineup.startersKnown ? "Your starters" : "Best lineup";
  const line = startersLine(lineup, stageOf(lineup) !== "read");
  return (
    <section class="ots-card otl-starters" aria-labelledby="otl-starters-title">
      {/* The whole card opens Lineup: the button is stretched over it. */}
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
      <ul class="otl-faces">
        {setStarters(lineup).map((starter, i) => (
          <Face key={`${starter.player?.playerId ?? "empty"}-${i}`} starter={starter} />
        ))}
      </ul>
      <p class="otl-starters-line">{line}</p>
    </section>
  );
}
