/**
 * The top of the preview (issue #3076): both teams and their expected totals, where each side is
 * stronger position by position, and three players to watch. Everything here is in the preview's
 * answer, the matchup's or the page's own lineup; nothing new is worked out on the server.
 */
import type { JSX } from "preact";

import { percent } from "../core/format";
import type { LeagueGameOut, LineupPlayerOut, MatchupOut, PreviewOut } from "../core/api.gen";
import { TeamDisc } from "../site/TeamDisc";
import { Tap } from "../player/Tap";
import { chanceOf } from "./around-words";
import { chance as inWords } from "./lineup-words";

/** What This week's own card knows about the same game. */
export interface PageMatchup {
  readonly week: number;
  readonly mineTeam: number;
  readonly theirTeam: number;
  /** The card's chance to win; `null` where it shows none. */
  readonly chance: number | null;
  /** The league's other games, as the page lists them. */
  readonly others: readonly LeagueGameOut[];
}

const total = (preview: PreviewOut, side: "mine" | "theirs"): number =>
  preview.positions.reduce((sum, row) => sum + row[side], 0);

function Team(props: {
  readonly name: string;
  readonly team: number | undefined;
  readonly mine?: boolean;
  readonly points: number;
  readonly ahead: boolean;
}): JSX.Element {
  return (
    <div class="otl-pre-team">
      <TeamDisc
        team={props.team ?? (props.mine === true ? 1 : 2)}
        name={props.name}
        mine={props.mine === true}
        size="l"
        plain={props.team === undefined}
      />
      <span class="otl-pre-name">{props.mine === true ? "You" : props.name}</span>
      <span class="otl-pre-total" data-ahead={props.ahead}>
        {props.points.toFixed(1)}
      </span>
    </div>
  );
}

/** Both teams, their expected totals and one bar: your chance to win, or without one the two
 * totals' shares. `chance` is the only chance to win on the sheet's first screen. */
export function Teams(props: {
  readonly preview: PreviewOut;
  readonly page: PageMatchup | undefined;
  readonly chance: number | null;
}): JSX.Element | null {
  const { preview, page, chance } = props;
  if (preview.positions.length === 0 || preview.them === null) return null;
  const mine = total(preview, "mine");
  const theirs = total(preview, "theirs");
  const share = chance ?? (mine + theirs > 0 ? mine / (mine + theirs) : 0.5);
  return (
    <section class="otl-pre-top" aria-label="Expected totals">
      <Team name={preview.me} team={page?.mineTeam} mine points={mine} ahead={mine > theirs} />
      <Team name={preview.them} team={page?.theirTeam} points={theirs} ahead={theirs > mine} />
      <div class="otl-pre-bar" aria-hidden="true">
        <span style={{ width: `${(share * 100).toFixed(1)}%` }} />
      </div>
      {chance !== null && <p class="otl-pre-chance">You: {inWords(chance)} to win</p>}
    </section>
  );
}

/** One row per position: your number, a bar leaning to the stronger side, their number. */
export function Positions({ preview }: { readonly preview: PreviewOut }): JSX.Element | null {
  if (preview.positions.length === 0 || preview.them === null) return null;
  const widest = Math.max(1, ...preview.positions.map((r) => Math.abs(r.mine - r.theirs)));
  return (
    <table class="otl-pre-spots">
      <caption>Where it is decided</caption>
      <thead class="ot-sr">
        <tr>
          <th scope="col">You</th>
          <th scope="col">Position</th>
          <th scope="col">{preview.them}</th>
        </tr>
      </thead>
      <tbody>
        {preview.positions.map((row) => {
          const lean = row.mine - row.theirs;
          return (
            <tr key={row.position}>
              <td data-ahead={lean > 0}>{row.mine.toFixed(1)}</td>
              <th scope="row">
                <span class="op-pos" data-pos={row.position}>
                  {row.position}
                </span>
                <span class="otl-pre-lean" aria-hidden="true">
                  <span
                    data-side={lean > 0 ? "mine" : "theirs"}
                    style={{ width: `${((Math.abs(lean) / widest) * 50).toFixed(1)}%` }}
                  />
                </span>
              </th>
              <td data-ahead={lean < 0}>{row.theirs.toFixed(1)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

interface Watched {
  readonly why: string;
  readonly player: LineupPlayerOut;
}

const best = (players: readonly (LineupPlayerOut | null)[]): LineupPlayerOut | undefined =>
  players
    .filter((p): p is LineupPlayerOut => p !== null)
    .sort((a, b) => b.projected - a.projected)[0];

/** Each side's best expected starter, and the stronger player of the widest gap between the
 * two players in one lineup spot who is neither of those. */
export function threeToWatch(both: MatchupOut, them: string): readonly Watched[] {
  const found: Watched[] = [];
  const mine = best(both.seats.map((s) => s.mine));
  const theirs = best(both.seats.map((s) => s.theirs));
  if (mine !== undefined) found.push({ why: "Your best", player: mine });
  if (theirs !== undefined) found.push({ why: "Their best", player: theirs });
  const gaps = both.seats
    .flatMap((s) =>
      s.mine === null || s.theirs === null
        ? []
        : [{ slot: s.slot, by: s.mine.projected - s.theirs.projected, seat: s }],
    )
    .sort((a, b) => Math.abs(b.by) - Math.abs(a.by));
  for (const gap of gaps) {
    const player = gap.by > 0 ? gap.seat.mine : gap.seat.theirs;
    if (player === null || found.some((f) => f.player.playerId === player.playerId)) continue;
    const side = gap.by > 0 ? "you" : them;
    found.push({ why: `Biggest gap, ${gap.slot}: ${side}`, player });
    break;
  }
  return found;
}

export function Watch(props: {
  readonly both: MatchupOut | null;
  readonly them: string | null;
}): JSX.Element | null {
  if (props.both === null || props.them === null) return null;
  const found = threeToWatch(props.both, props.them);
  if (found.length === 0) return null;
  return (
    <section class="otl-pre-watch">
      <h3>Three to watch</h3>
      <ul>
        {found.map(({ why, player }) => (
          <li key={why} class="ot-taps">
            <Tap player={player} />
            <span class="otl-pre-who">{player.name}</span>
            <span class="otl-pre-points">{player.projected.toFixed(1)} expected</span>
            <span class="otl-pre-why">{why}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The league's other games as rows of two teams, the favorite's chance in bold. */
export function Games({ games }: { readonly games: readonly LeagueGameOut[] }): JSX.Element {
  return (
    <ul class="otl-pre-games">
      {games.map((game) => (
        <li key={game.first.teamId}>
          {[game.first, game.second].map((side) => {
            const mine = chanceOf(game, side);
            const other = chanceOf(game, side === game.first ? game.second : game.first);
            return (
              <span key={side.teamId} data-ahead={(mine ?? 0) > (other ?? 1)}>
                <TeamDisc team={Number(side.teamId)} name={side.name} size="s" />
                <span class="otl-pre-who">{side.name}</span>{" "}
                {mine !== null && <span>{percent(mine)}</span>}
              </span>
            );
          })}
        </li>
      ))}
    </ul>
  );
}
