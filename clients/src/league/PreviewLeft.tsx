/**
 * The preview once a starter's game has begun (issue #3173): the score so far, the chance as
 * it is now and the starters whose games aren't over. Points already scored are never called
 * expected. Every number is one the answers already carry.
 */
import type { JSX } from "preact";

import type { LineupPlayerOut, MatchupOut, PreviewOut } from "../core/api.gen";
import { Tap } from "../player/Tap";
import type { PreviewData } from "../share/preview-card";
import { type PageMatchup, Teams } from "./PreviewMatchup";
import { notRated, onHisBye, satOut, seatStage, seatWhen, SITS } from "./seat-game";

/** Whether he still has some of a game to play this week. */
export function stillToPlay(player: LineupPlayerOut): boolean {
  if (onHisBye(player) || satOut(player)) return false;
  const stage = seatStage(player);
  if (stage === "done") return false;
  return !(stage === "before" && player.injury !== null && SITS.has(player.injury));
}

/** "12.3 expected" before his game, "8.4 so far" once he has points. */
export function pointsWords(player: LineupPlayerOut): string {
  if (typeof player.scored === "number") return `${player.scored.toFixed(1)} so far`;
  return notRated(player) ? "" : `${player.projected.toFixed(1)} expected`;
}

/** The same with what he is expected to end on, for the list of who is left. */
function bothWords(player: LineupPlayerOut): string {
  const words = pointsWords(player);
  if (typeof player.scored !== "number" || player.unrated === true) return words;
  return `${words} · ${player.projected.toFixed(1)} expected`;
}

export function leftOf(
  both: MatchupOut,
  side: "mine" | "theirs",
): readonly { readonly slot: string; readonly player: LineupPlayerOut }[] {
  return both.seats.flatMap((seat) => {
    const player = seat[side];
    return player !== null && stillToPlay(player) ? [{ slot: seat.slot, player }] : [];
  });
}

/** Both scores so far: the card's own, else the lineups'. */
export function scoresSoFar(
  page: PageMatchup | undefined,
  both: MatchupOut | null,
): { readonly mine: number; readonly theirs: number } | null {
  const mine = page?.score?.mine ?? both?.mine.scored ?? null;
  const theirs = page?.score?.theirs ?? both?.theirs.scored ?? null;
  return mine === null || theirs === null ? null : { mine, theirs };
}

/** What "Copy" and the picture carry after kickoff: nothing about my plans. */
export function leftData(
  preview: PreviewOut,
  page: PageMatchup | undefined,
  both: MatchupOut | null,
): PreviewData {
  const them = preview.them ?? "Them";
  const score = scoresSoFar(page, both);
  const headline =
    score === null
      ? `${preview.me} and ${them}: who is still to play`
      : `${preview.me} ${score.mine.toFixed(1)}, ${them} ${score.theirs.toFixed(1)}`;
  const line = (name: string, side: "mine" | "theirs"): string => {
    const names = leftOf(both as MatchupOut, side).map(({ player }) => player.name);
    return names.length === 0
      ? `${name}: nobody left to play.`
      : `${name} still to play: ${names.join(", ")}.`;
  };
  const sentences = both === null ? [] : [line(preview.me, "mine"), line(them, "theirs")];
  return { week: preview.week, headline, sentences, title: "still to play" };
}

function List(props: {
  readonly title: string;
  readonly side: "mine" | "theirs";
  readonly both: MatchupOut;
}): JSX.Element {
  const found = leftOf(props.both, props.side);
  return (
    <>
      <h3>{props.title}</h3>
      {found.length === 0 ? (
        <p class="otl-note">Nobody left to play.</p>
      ) : (
        <ul class="otl-pre-left">
          {found.map(({ slot, player }) => (
            <li key={`${slot}-${player.playerId}`} class="ot-taps">
              <Tap player={player} />
              <span class="otl-pre-who">{player.name}</span>
              <span class="otl-pre-points">{bothWords(player)}</span>
              <span class="otl-pre-why">
                {[slot, seatWhen(player, props.both.current)].filter(Boolean).join(" · ")}
              </span>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

export function Left(props: {
  readonly preview: PreviewOut;
  readonly page: PageMatchup | undefined;
  readonly chance: number | null;
  /** `null` until read. */
  readonly both: MatchupOut | null;
}): JSX.Element {
  const { preview, page, chance, both } = props;
  const score = scoresSoFar(page, both);
  return (
    <>
      <Teams preview={preview} page={page} chance={chance} score={score} />
      {both === null ? (
        <p class="otl-note" role="status">
          Reading the lineups…
        </p>
      ) : (
        <>
          <List title="Your starters still to play" side="mine" both={both} />
          <List title={`${preview.them ?? "Their"}: still to play`} side="theirs" both={both} />
        </>
      )}
    </>
  );
}
