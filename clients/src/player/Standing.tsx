/** Where he stands at his position (#1967), in the player view before the season: a bar for
 * each player by value, two sentences, the players around him and where he usually goes.
 * Its facts are board/standing.ts's. */
import type { JSX } from "preact";

import type { Standing } from "../board/standing";
import type { BoardPlayer } from "../core/api.gen";
import { injuryView } from "../core/injury";
import { PlayerPic } from "../ui/PlayerPic";
import type { SheetProps } from "./PlayerSheet";

/** The chart says nothing the sentences and rows don't, so screen readers skip it. */
function Chart(props: { readonly standing: Standing }): JSX.Element {
  const { bars, rank } = props.standing;
  return (
    <div class="otv-drop-chart" aria-hidden="true">
      {bars.map((bar, i) => (
        <span key={bar.playerId} class="otv-drop" data-him={bar.him} data-gap={bar.newTier}>
          <i style={{ height: `${(bar.height * 100).toFixed(1)}%` }} />
          {bar.him && (
            // Held by its own share of the width, so it never leaves the chart at an end.
            <b style={{ transform: `translateX(-${((i / (bars.length - 1)) * 100).toFixed(1)}%)` }}>
              {rank}
            </b>
          )}
        </span>
      ))}
    </div>
  );
}

function Row(props: {
  readonly player: BoardPlayer;
  readonly him: boolean;
  readonly platform: SheetProps["platform"];
  readonly onOpen: () => void;
}): JSX.Element {
  const { player, him } = props;
  const hurt = injuryView(player.injury);
  const inside = (
    <>
      <PlayerPic player={player} source={props.platform} size="s" />
      <span class="otv-near-name">
        {player.name}
        {player.team !== null && <small> {player.team}</small>}
        {hurt !== null && <small class="otv-near-hurt"> {hurt.tag}</small>}
      </span>
      <span class="otv-near-value">
        <span class="ot-sr">value </span>
        {player.value.toFixed(0)}
      </span>
    </>
  );
  return (
    <li>
      {him ? (
        <span class="otv-near-row" aria-current="true">
          {inside}
        </span>
      ) : (
        <button type="button" class="otv-near-row" onClick={props.onOpen}>
          {inside}
        </button>
      )}
    </li>
  );
}

export function StandingPart(props: {
  readonly standing: Standing;
  readonly platform: SheetProps["platform"];
  readonly onOpen: (player: BoardPlayer) => void;
}): JSX.Element {
  const { standing, platform, onOpen } = props;
  return (
    <>
      {(standing.bars.length > 0 || standing.sentences.length > 0) && (
        <section class="otv-standing">
          <h3>{standing.title}</h3>
          {standing.bars.length > 0 && <Chart standing={standing} />}
          {standing.sentences.map((sentence) => (
            <p key={sentence}>{sentence}</p>
          ))}
        </section>
      )}
      {standing.near.length > 1 && (
        <ol class="otv-near" aria-label="Players around him at his position">
          {standing.near.map((player) => (
            <Row
              key={player.playerId}
              player={player}
              him={player.playerId === standing.himId}
              platform={platform}
              onOpen={() => onOpen(player)}
            />
          ))}
        </ol>
      )}
      {standing.pick !== "" && <p class="otv-usual">{standing.pick}</p>}
    </>
  );
}
