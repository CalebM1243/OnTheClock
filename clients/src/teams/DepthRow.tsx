/** One man on the chart: his place, picture and name, injury, "Next up", and who has him. */
import type { JSX } from "preact";

import type { SpotOut } from "../core/api.gen";
import { injuryView } from "../core/injury";
import { Tap, type TapPlayer } from "../player/Tap";
import { PlayerPic } from "../ui/PlayerPic";
import { StatusTag } from "../ui/StatusTag";
import { depthWords } from "./words";
import { YOURS } from "./owners";

/** What the row knows of the league the page is showing. */
export interface LeagueView {
  /** The id the player view is asked about, or `null` when it must be told here. */
  readonly ask: (player: SpotOut) => string | null;
  readonly owner: (player: SpotOut, position: string) => string | null;
}

/** He as the player view shows him: asked about in the league, or (without one) the little
 * this page knows. */
function tapped(
  player: SpotOut,
  position: string,
  team: string,
  next: string | null,
  league: LeagueView | null,
): TapPlayer {
  const base = {
    name: player.name,
    position,
    team,
    injury: player.injury,
  };
  const id = league?.ask(player) ?? null;
  if (id !== null) return { ...base, playerId: id };
  const injury = injuryView(player.injury);
  return {
    ...base,
    playerId: player.playerId,
    facts: {
      tiles: [
        { name: "Depth chart", value: depthWords(player, position) },
        ...(injury === null
          ? []
          : [{ name: "Listed", value: injury.words, under: player.bodyPart ?? undefined }]),
        ...(next === null ? [] : [{ name: "Next game", value: next }]),
      ],
      ways: [{ label: "See the Board", href: "/app/board/" }],
    },
  };
}

export function DepthRow(props: {
  readonly player: SpotOut;
  readonly position: string;
  readonly team: string;
  /** The next game in words ("@ BUF"), if the schedule has one. */
  readonly next: string | null;
  readonly league: LeagueView | null;
}): JSX.Element {
  const { player, position, team, league } = props;
  const owner = league?.owner(player, position) ?? null;
  return (
    <li class="ont-row ot-taps">
      <span class="ont-place" aria-hidden="true">
        {player.place}
      </span>
      <Tap
        player={tapped(player, position, team, props.next, league)}
        pic={
          <PlayerPic
            source="sleeper"
            player={{ playerId: player.playerId, name: player.name, position, team }}
          />
        }
      />
      <span class="ont-who">
        <strong>{player.name}</strong>
        <span class="ont-marks">
          {player.injury !== null && <StatusTag status={player.injury} short />}
          {player.injury !== null && player.bodyPart !== null && (
            <span class="ont-part">{player.bodyPart}</span>
          )}
          {player.nextUp && <span class="ont-next-up">Next up</span>}
        </span>
      </span>
      {owner !== null && (
        <span class="ont-owner" data-mine={owner === YOURS ? "true" : undefined}>
          {owner}
        </span>
      )}
    </li>
  );
}
