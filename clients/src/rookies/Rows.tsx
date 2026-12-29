/** One rookie, as a table row on a laptop and as a short card on a phone (#2807). */
import type { JSX } from "preact";

import type { NotesState } from "../board/use-notes";
import type { Rookie } from "../core/api.gen";
import { Tap, type TapPlayer } from "../player/Tap";
import { PlayerPic } from "../ui/PlayerPic";
import { StatusTag } from "../ui/StatusTag";
import { Star, TagsContext } from "../ui/tags";
import { depthWords, draftWords, movedMark, movedWords } from "./words";

export interface RowProps {
  readonly player: Rookie;
  readonly days: number | null;
  readonly notes: NotesState;
  /** Whether the depth charts can be read at all. */
  readonly charts: boolean;
}

const NONE = "—";
const whole = (value: number | null): string => (value === null ? NONE : String(Math.round(value)));

function asTap(player: Rookie, days: number | null): TapPlayer {
  const tiles = [
    { name: "Our rank", value: player.valueRank === null ? "" : String(player.valueRank) },
    { name: "Average pick", value: player.adp === null ? "" : player.adp.toFixed(0) },
    { name: "Projected points", value: player.points === null ? "" : player.points.toFixed(0) },
    { name: "Depth chart", value: player.depth === null ? "" : String(player.depth) },
    { name: "NFL draft pick", value: player.draftPick === null ? "" : String(player.draftPick) },
  ].filter((t) => t.value !== "");
  const note = movedWords(player, days);
  return {
    playerId: player.playerId,
    name: player.name,
    position: player.position,
    team: player.team,
    facts: note === "" ? { tiles } : { tiles, note },
  };
}

function Face(props: RowProps): JSX.Element {
  const { player, days } = props;
  return <Tap player={asTap(player, days)} pic={<PlayerPic player={player} source="sleeper" />} />;
}

function Who(props: { readonly player: Rookie }): JSX.Element {
  const { player } = props;
  return (
    <>
      <b>{player.name}</b>{" "}
      <small>
        <span class="op-pos" data-pos={player.position}>
          {player.position}
        </span>{" "}
        {player.team ?? "no club"}
      </small>{" "}
      {player.injury !== null && <StatusTag status={player.injury} />}
    </>
  );
}

function Moved(props: RowProps): JSX.Element | null {
  const moved = movedMark(props.player, props.days);
  if (moved === null) return null;
  return (
    <span class="otr-moved" data-way={moved.earlier ? "up" : "down"}>
      <span aria-hidden="true">
        {moved.earlier ? "▲" : "▼"} {moved.picks}
      </span>
      <span class="ot-sr">{moved.said}</span>
    </span>
  );
}

function ListStar(props: RowProps): JSX.Element {
  const { player, notes } = props;
  const note = notes.byId.get(player.playerId);
  const tags = new Map(note === undefined ? [] : [[player.playerId, note]]);
  return (
    <TagsContext.Provider value={tags}>
      <Star playerId={player.playerId} name={player.name} />
    </TagsContext.Provider>
  );
}

/** A press anywhere on the row opens him, as his picture does; the star keeps its own. */
function openRow(event: MouseEvent): void {
  const target = event.target as HTMLElement;
  if (target.closest("button, a") !== null) return;
  (event.currentTarget as HTMLElement).querySelector<HTMLButtonElement>(".ot-tap")?.click();
}

export function TableRow(props: RowProps): JSX.Element {
  const { player, days, charts } = props;
  return (
    <tr class="otr-row" onClick={openRow}>
      <th scope="row">
        <span class="otr-who">
          <Face {...props} />
          <span class="otr-name">
            <Who player={player} />
          </span>
        </span>
      </th>
      <td>{whole(player.valueRank)}</td>
      <td>{whole(player.adp)}</td>
      {days !== null && (
        <td>
          <Moved {...props} />
        </td>
      )}
      <td>{whole(player.points)}</td>
      {charts && <td>{depthWords(player) || NONE}</td>}
      <td class="otr-draft">{draftWords(player) || NONE}</td>
      <td>
        <ListStar {...props} />
      </td>
    </tr>
  );
}

export function Card(props: RowProps): JSX.Element {
  const { player, charts } = props;
  const where = [
    charts && player.depth !== null ? `${depthWords(player)} on the chart` : "",
    draftWords(player),
  ].filter((w) => w !== "");
  return (
    <li class="otr-row otr-card ot-taps">
      <Face {...props} />
      <div class="otr-main">
        <p class="otr-name">
          <Who player={player} />
        </p>
        {where.length > 0 && <p class="otr-where">{where.join(" · ")}</p>}
        <dl class="otr-figures">
          <div>
            <dt>Our rank</dt>
            <dd>{whole(player.valueRank)}</dd>
          </div>
          <div>
            <dt>Avg pick</dt>
            <dd>
              {whole(player.adp)} <Moved {...props} />
            </dd>
          </div>
          <div>
            <dt>Points</dt>
            <dd>{whole(player.points)}</dd>
          </div>
        </dl>
      </div>
      <ListStar {...props} />
    </li>
  );
}
