/** Over both lineups: the way from one game of the week to the next, and the score of a game
 * that isn't mine (issue #2005). A rival's game is shown, never advised on. Loaded with the
 * page (Versus.tsx). */
import type { JSX } from "preact";

import type { AroundOut, LeagueGameOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { asOfWords } from "./AroundLeague";
import { callOf, leftText, score, winnerOf } from "./around-words";
import type { Step } from "./both-games";
import { GameRows } from "./GameRows";

export function GameSteps(props: {
  readonly steps: readonly Step[];
  readonly team: string | null;
  readonly onStep: (team: string | null) => void;
}): JSX.Element | null {
  const { steps, team } = props;
  const at = steps.findIndex((step) => step.team === team);
  if (steps.length < 2 || at < 0) return null;
  const button = (to: number, words: string, icon: "chevron-left" | "chevron-right") => {
    const step = steps[to];
    const glyph = <Icon name={icon} />;
    return (
      <button
        type="button"
        class="ot-btn otvs-step"
        // Not `disabled`, which would drop the focus of one who steps to the end.
        aria-disabled={step === undefined}
        onClick={() => step && props.onStep(step.team)}
      >
        {icon === "chevron-left" && glyph}
        <span>{words}</span>
        {icon === "chevron-right" && glyph}
      </button>
    );
  };
  return (
    <nav class="otvs-steps" aria-label="Games this week">
      {button(at - 1, "Previous game", "chevron-left")}
      <span class="otvs-at" role="status">
        {at + 1} of {steps.length}
      </span>
      {button(at + 1, "Next game", "chevron-right")}
      {team !== null && steps[0]?.team === null && (
        <button type="button" class="ot-btn otvs-home" onClick={() => props.onStep(null)}>
          Back to your game
        </button>
      )}
    </nav>
  );
}

/** A rival game's two teams, their scores and who is left to play, and its forecast where
 * "Around the league" has one: the same numbers as there. */
export function RivalScore(props: {
  readonly game: LeagueGameOut;
  readonly around: AroundOut | null;
}): JSX.Element {
  const { game, around } = props;
  const before = around?.before ?? false;
  const call = callOf(game);
  const asOf = around?.asOf ?? null;
  const [a, b] = [game.first, game.second];
  return (
    <section class="ots-card otvs-rival" aria-label={`${a.name} and ${b.name}`}>
      <div class="otl-game">
        <GameRows
          sides={[a, b].map((side) => ({
            team: Number(side.teamId),
            name: side.name,
            points: before ? null : score(side.points),
            left: before ? null : leftText(side),
          }))}
          winner={winnerOf(game)}
          mine={null}
          opens
        />
        {call !== null && (
          <p class="otl-gamecall">
            {call.lead !== null && <b>{call.lead}</b>} {call.rest}
          </p>
        )}
      </div>
      {asOf !== null && <p class="otl-note">{asOfWords(asOf, Date.now(), "the league")}</p>}
    </section>
  );
}
