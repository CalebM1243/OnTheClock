/** One player's split shown large: a teammate to pick, both averages, and a bar a game. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { PlayerSplits, SplitGame, TeammateSplit } from "../core/api.gen";
import { Bars, Games, homeAway, side, where, Who } from "./Rows";

/** A bar for every game, filled when the teammate played, outlined when he didn't. */
export function Chart(props: {
  readonly splits: PlayerSplits;
  readonly split: TeammateSplit;
}): JSX.Element {
  const most = Math.max(1, ...props.splits.games.map((g) => g.points));
  const said = (game: SplitGame): string => side(props.split, game.week) || "Neither";
  const name = props.split.player.name;
  return (
    <>
      <ol class="otww-chart" aria-label="Points in each game">
        {props.splits.games.map((game) => (
          <li key={game.week}>
            <span class="otww-points">{game.points}</span>
            <span class="otww-column" aria-hidden="true">
              <span
                data-side={said(game)}
                style={{ height: `${Math.max((100 * game.points) / most, 2)}%` }}
              />
            </span>
            <span class="otww-week">{game.week}</span>
            <span class="ot-sr">{`${where(game)} ${said(game)} ${name}`}</span>
          </li>
        ))}
      </ol>
      <ul class="otww-key">
        <li data-side="With">{`${name} played`}</li>
        <li data-side="Without">{`${name} didn't`}</li>
        {props.splits.games.some((g) => said(g) === "Neither") && (
          <li data-side="Neither">Neither</li>
        )}
      </ul>
    </>
  );
}

function Share(props: { readonly player: string; readonly split: TeammateSplit }): JSX.Element {
  const [Sheet, setSheet] = useState<(typeof import("./ShareSplit"))["SplitSheet"] | null>(null);
  const [open, setOpen] = useState(false);
  const { split } = props;
  const press = (): void => {
    setOpen(true);
    void import("./ShareSplit").then(
      (module) => setSheet(() => module.SplitSheet),
      () => setOpen(false),
    );
  };
  return (
    <>
      <button type="button" class="ot-btn" onClick={press}>
        Share as a picture
      </button>
      {open && Sheet !== null && (
        <Sheet
          data={{
            player: props.player,
            teammate: split.player.name,
            withHim: split.withHim,
            withoutHim: split.withoutHim,
          }}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}

export function Chosen(props: {
  readonly splits: PlayerSplits;
  readonly mate: string;
  readonly onMate: (playerId: string) => void;
}): JSX.Element {
  const { splits } = props;
  const player = splits.player;
  const split =
    splits.teammates.find((t) => t.player.playerId === props.mate) ?? splits.teammates[0];
  if (player === null || split === undefined) {
    return (
      <p class="ots-card otww-note">
        {splits.closed ?? "No teammate of his has missed enough of his games to compare."}
      </p>
    );
  }
  const home = homeAway(splits);
  return (
    <section class="ots-card otww-card otsp" aria-labelledby="otww-chosen">
      <h2 id="otww-chosen">
        <Who player={player} platform="sleeper" />
      </h2>
      <div class="ot-chips" role="group" aria-label="Teammate">
        {splits.teammates.map((t) => (
          <button
            key={t.player.playerId}
            type="button"
            aria-pressed={t === split}
            onClick={() => props.onMate(t.player.playerId)}
          >
            {t.player.name}
          </button>
        ))}
      </div>
      <Who player={split.player} platform="sleeper" />
      <div class="otww-large">
        <Bars split={split} />
      </div>
      <Chart splits={splits} split={split} />
      {home !== "" && <p class="otsp-note">{home}</p>}
      <details>
        <summary>The games</summary>
        <Games splits={splits} split={split} />
      </details>
      <Share player={player.name} split={split} />
    </section>
  );
}
