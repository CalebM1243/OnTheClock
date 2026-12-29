/**
 * Both lineups of one finished game on the Week recap (issue #2044), in the look of this
 * week's Both lineups. Everything shown is already in the recap's answer, so opening it asks
 * the server nothing. Loaded with `import()` by PastGameButton.tsx.
 */
import type { JSX } from "preact";

import type { StoryPlayerLineOut, WeekStory } from "../core/api.gen";
import { shortName } from "../core/short-name";
import { Tap } from "../player/Tap";
import { BOTH_CSS } from "./both.styles";
import { pictured } from "./LeadGame";
import { More } from "./More";
import { addsUp, pairStarters, pairUp, type PastRow } from "./past-game";
import { gamePts, pts } from "./pts";
import { TeamTap } from "./TeamTap";

type Game = WeekStory["games"][number];
type Side = Game["first"];

const PAST_CSS = `
.otw-past { min-width: 0; }
.otw-past .otl-note { margin: 0 0 var(--ot-space-2); }
.otw-who { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; line-height: 1.25; }
.otw-total { display: block; color: var(--ot-text); font-family: var(--ot-font-head); font-size: var(--ot-text-xl); font-variant-numeric: tabular-nums; }
.otw-total[data-lower="true"] { color: var(--ot-muted); font-weight: 600; }
`;

export interface PastGameProps {
  readonly game: Game;
  /** The person's own team, whose column stands on the left. */
  readonly mine: number | null;
}

function Man({
  player,
  slot,
}: {
  readonly player: StoryPlayerLineOut | null;
  /** The position named between the two columns, when it is both players'. */
  readonly slot: string | null;
}): JSX.Element | null {
  if (player === null) return null;
  const position = player.position === slot ? null : player.position;
  return (
    <span class="otvs-man ot-taps">
      <Tap player={pictured(player)} />
      <strong class="otvs-name">
        <span class="otvs-short" aria-hidden="true">
          {shortName(player.name, player.position)}
        </span>
        <span class="otvs-full">{player.name}</span>
      </strong>
      <span class="otvs-line">
        <span class="otvs-score">
          <span class="otvs-pts">{pts(player.points)}</span>
        </span>{" "}
        {position !== null && (
          <span class="otvs-meta">
            <span class="op-pos" data-pos={position}>
              {position}
            </span>
          </span>
        )}
      </span>
    </span>
  );
}

/** The position between the columns: the one both share, or the only player's. "Flex" where a
 * left-over row pairs two positions. */
function shared({ first, second, flex }: PastRow): string | null {
  if (first === null) return second?.position ?? null;
  if (second === null || second.position === first.position) return first.position;
  return flex === true ? "Flex" : null;
}

interface Head {
  readonly name: string;
  /** Set where the heading opens the team. */
  readonly tap?: { readonly team: number; readonly name: string; readonly mine: boolean };
  /** Null where the players' points don't add up to it. */
  readonly total: string | null;
  readonly lower: boolean;
}

function Columns(props: {
  readonly caption: string;
  readonly heads: readonly [Head, Head];
  readonly rows: readonly PastRow[];
}): JSX.Element {
  return (
    <table class="otvs-table">
      <caption class="ot-sr">{props.caption}</caption>
      <thead>
        <tr>
          <ColumnHead head={props.heads[0]} />
          <th scope="col">
            <span class="ot-sr">Position</span>
          </th>
          <ColumnHead head={props.heads[1]} />
        </tr>
      </thead>
      <tbody>
        {props.rows.map((row, i) => {
          const slot = shared(row);
          return (
            <tr key={i}>
              <td>
                <Man player={row.first} slot={slot} />
              </td>
              <th scope="row" class="otvs-slot">
                {slot}
              </th>
              <td>
                <Man player={row.second} slot={slot} />
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function ColumnHead({ head }: { readonly head: Head }): JSX.Element {
  return (
    <th scope="col">
      {head.tap !== undefined && <TeamTap {...head.tap} size="s" alone />}
      <span class="otw-who">{head.name}</span>
      {head.total !== null && (
        <>
          {" "}
          <span class="otw-total" data-lower={head.lower}>
            {head.total}
          </span>
        </>
      )}
    </th>
  );
}

/** "You left 14.2 on the bench.", for each side whose best lineup is known. */
function leftSentence(sides: readonly Side[], mine: number | null): string {
  return sides
    .flatMap((side) => {
      if (side.leftOnBench === null) return [];
      const who = side.team === mine ? "You" : side.name;
      const left = side.leftOnBench < 0.005 ? "nothing" : pts(side.leftOnBench);
      return [`${who} left ${left} on the bench.`];
    })
    .join(" ");
}

function headsOf(sides: readonly [Side, Side], mine: number | null): readonly [Head, Head] {
  const [a, b] = sides;
  const known = addsUp(a) && addsUp(b);
  const shown = gamePts(a.points, b.points);
  const head = (side: Side, i: 0 | 1, other: Side): Head => ({
    name: side.team === mine ? "You" : side.name,
    tap: { team: side.team, name: side.name, mine: side.team === mine },
    total: known ? shown[i] : null,
    lower: known && side.points < other.points,
  });
  return [head(a, 0, b), head(b, 1, a)];
}

export function PastGame({ game, mine }: PastGameProps): JSX.Element {
  const sides: readonly [Side, Side] =
    game.second.team === mine ? [game.second, game.first] : [game.first, game.second];
  const heads = headsOf(sides, mine);
  const bench = pairUp(sides[0].bench, sides[1].bench);
  const left = leftSentence(sides, mine);
  return (
    <div class="otw-past otvs-card">
      <style>{BOTH_CSS + PAST_CSS}</style>
      {left !== "" && <p class="otl-note">{left}</p>}
      <Columns
        caption="Starters"
        heads={heads}
        rows={pairStarters(sides[0].starters, sides[1].starters)}
      />
      {bench.length > 0 && (
        <More label="Bench">
          <Columns
            caption="Benches"
            heads={[
              { name: heads[0].name, total: null, lower: false },
              { name: heads[1].name, total: null, lower: false },
            ]}
            rows={bench}
          />
        </More>
      )}
    </div>
  );
}
