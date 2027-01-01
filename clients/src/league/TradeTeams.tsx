/**
 * "Teams" on Trades (issue #2950): every team's place at each position in one grid, and one
 * tap to a team's players. It describes and advises nothing: a test on past seasons found
 * no gain in aiming trades at another team's needs (trades/strengths.py), so no words here
 * say whom to ask.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { StrengthsOut, TradeLeagueOut, TradePlayerOut, TradeTeamOut } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { Tap, TapName } from "../player/Tap";
import { ProblemRow } from "../site/Problem";
import { TeamDisc } from "../site/TeamDisc";
import type { LeagueFetch, Platform } from "./load";
import { Loading } from "./Loading";
import { Pic } from "./pics";
import { useStrengths } from "./Strengths";
import { teamNumber } from "./TradePieces";
import { WANTED, type Wanted } from "./TradeWants";
import type { Side, TeamPicks } from "./use-team-picks";

export interface TradeTeamsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly league: TradeLeagueOut;
  readonly onCheck: (teamId: string) => void;
  readonly picks: TeamPicks;
  /** Why no trade can be made (switched off, past the deadline); `null`: one can. */
  readonly closed: string | null;
  /** Checks what is picked. */
  readonly onPicked: (teamId: string, mine: string[], theirs: string[]) => void;
  /** Null where there are no trade ideas (a league that keeps players). */
  readonly onFind: ((wants: Wanted | null) => void) | null;
}

/** The share of a team's games won, a tie as half; 0 before any. */
function winShare(record: string): number {
  const [won = 0, lost = 0, tied = 0] = record.split("-").map(Number);
  const games = won + lost + tied;
  return games > 0 ? (won + tied / 2) / games : 0;
}

type Places = ReadonlyMap<string, number>;

/** Each team's place at each position, by team id. A team with nobody who can play has none. */
function placesOf(found: StrengthsOut): ReadonlyMap<string, Places> {
  return new Map(
    found.teams.map((t) => [
      String(t.team),
      new Map(t.positions.map((p) => [p.position, p.place])),
    ]),
  );
}

/** Your own team first; then by the place at `by`, else by record. */
export function ordered(
  teams: readonly TradeTeamOut[],
  places: ReadonlyMap<string, Places>,
  by: string | null,
): readonly TradeTeamOut[] {
  const at = (t: TradeTeamOut): number =>
    by === null ? -winShare(t.record) : (places.get(t.teamId)?.get(by) ?? Infinity);
  return [...teams].sort((a, b) => Number(b.mine) - Number(a.mine) || at(a) - at(b) || 0);
}

/** Top, middle or bottom third of the teams ranked. */
export function thirdOf(place: number, teams: number): "top" | "middle" | "bottom" {
  if (place * 3 <= teams) return "top";
  return (place - 1) * 3 >= teams * 2 ? "bottom" : "middle";
}

export function TradeTeams(props: TradeTeamsProps): JSX.Element {
  const { loaded, again } = useStrengths(props);
  if (loaded === null) return <Loading shape="none">Reading each team's strength…</Loading>;
  if (loaded.kind === "problem") {
    return <ProblemRow part="Teams" message={loaded.message} onRetry={again} />;
  }
  if (loaded.kind === "none" || loaded.strengths.teams.length === 0) {
    return <p>There is nothing to compare for this league yet.</p>;
  }
  return <Grid {...props} found={loaded.strengths} />;
}

function Grid(props: TradeTeamsProps & { readonly found: StrengthsOut }): JSX.Element {
  const { league, found } = props;
  const [by, setBy] = useState<string | null>(null);
  const { opened, open } = props.picks;
  const columns = found.teams[0]?.positions.map((p) => p.position) ?? [];
  const places = placesOf(found);
  const team = league.teams.find((t) => t.teamId === opened);
  return (
    <section class="otl-tt" aria-labelledby="otl-tt-title">
      <h2 id="otl-tt-title" tabIndex={-1} data-page-heading>
        Strong and thin spots
      </h2>
      <p class="otl-team-sub">
        Each number is the team's place at that position, by expected points over the weeks left
        {league.keepsPlayers ? " this season" : ""}. Tap a team to see its players.
      </p>
      <Sorting columns={columns} by={by} onBy={setBy} />
      <div class="otl-tt-cols">
        <table class="otl-tgrid">
          <caption class="otl-sr">Each team's place at each position</caption>
          <thead>
            <tr>
              <th scope="col">Team</th>
              {columns.map((c) => (
                <th key={c} scope="col">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {ordered(league.teams, places, by).map((t) => (
              <Row
                key={t.teamId}
                team={t}
                columns={columns}
                places={places.get(t.teamId)}
                of={found.teams.length}
                open={t.teamId === opened}
                onOpen={() => open(t.teamId === opened ? null : t.teamId, league.teams)}
              />
            ))}
          </tbody>
        </table>
        {team !== undefined && (
          <Opened key={team.teamId} {...props} team={team} columns={columns} by={by} />
        )}
      </div>
    </section>
  );
}

function Sorting(props: {
  readonly columns: readonly string[];
  readonly by: string | null;
  readonly onBy: (by: string | null) => void;
}): JSX.Element {
  return (
    <div class="otl-tt-sort">
      <span id="otl-strong-at">Strong at</span>
      <div class="ot-seg otl-wants" role="group" aria-labelledby="otl-strong-at">
        {props.columns.map((c) => (
          <button
            key={c}
            type="button"
            aria-pressed={props.by === c}
            onClick={() => props.onBy(props.by === c ? null : c)}
          >
            {c}
          </button>
        ))}
      </div>
    </div>
  );
}

function Row(props: {
  readonly team: TradeTeamOut;
  readonly columns: readonly string[];
  readonly places: Places | undefined;
  readonly of: number;
  readonly open: boolean;
  readonly onOpen: () => void;
}): JSX.Element {
  const { team, places } = props;
  return (
    <tr data-mine={team.mine ? "" : undefined} data-open={props.open ? "" : undefined}>
      <th scope="row">
        {/* The whole row opens it for a finger; the button is for the keyboard. */}
        <button type="button" aria-expanded={props.open} onClick={props.onOpen}>
          <TeamDisc team={teamNumber(team.teamId)} name={team.label} mine={team.mine} size="s" />
          <span class="otl-tgrid-name">{team.label}</span>
          {team.mine && <span class="otl-sr"> (you)</span>}
        </button>
      </th>
      {props.columns.map((c) => {
        const place = places?.get(c);
        return (
          <td key={c} onClick={props.onOpen}>
            {place === undefined ? (
              <span>–</span>
            ) : (
              <span data-third={thirdOf(place, props.of)}>{ordinal(place)}</span>
            )}
          </td>
        );
      })}
    </tr>
  );
}

const A_PLAYER: Record<Wanted, string> = {
  QB: "a quarterback",
  RB: "a running back",
  WR: "a wide receiver",
  TE: "a tight end",
};

/** The opened team: its players by position, yours beside them, and the two ways on. */
function Opened(
  props: TradeTeamsProps & {
    readonly team: TradeTeamOut;
    readonly columns: readonly string[];
    readonly by: string | null;
  },
): JSX.Element {
  const { team, league } = props;
  const mine = league.teams.find((t) => t.mine);
  const card = useRef<HTMLElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    title.current?.focus({ preventScroll: true });
    card.current?.scrollIntoView?.({ block: "nearest" });
  }, []);
  const picking = team.mine || mine === undefined ? null : picker(props);
  const beside = team.mine ? undefined : mine;
  const wanted = WANTED.find((w) => w === props.by) ?? null;
  return (
    <section ref={card} class="ots-card otl-opened" aria-labelledby="otl-opened-title">
      <h3 id="otl-opened-title" ref={title} tabIndex={-1}>
        {team.label}
        {team.mine ? " (you)" : ""}
      </h3>
      {typeof team.tendency === "string" && <p class="otl-team-sub">{team.tendency}</p>}
      {team.players.length === 0 && <p class="otl-team-sub">This team has no players.</p>}
      {props.columns.map((c) => (
        <Position key={c} position={c} team={team} beside={beside} picking={picking} />
      ))}
      <p class="otl-fig-under">Points: expected over the weeks left.</p>
      {!team.mine && (
        <div class="otl-idea-do">
          {picking !== null && !props.picks.picking && (
            <button type="button" class="ot-btn" data-kind="primary" onClick={startPicking}>
              Pick players
            </button>
          )}
          <button type="button" class="ot-btn" onClick={() => props.onCheck(team.teamId)}>
            Check a trade with them
          </button>
          {props.onFind !== null && (
            <button type="button" class="ot-btn" onClick={() => props.onFind?.(wanted)}>
              {wanted === null ? "Find a trade" : `Find a trade for ${A_PLAYER[wanted]}`}
            </button>
          )}
        </div>
      )}
      {picking !== null && mine !== undefined && <PickBar {...props} team={team} mine={mine} />}
    </section>
  );

  /** The keyboard goes on to the first check mark, the button being gone. */
  function startPicking(): void {
    props.picks.start();
    card.current?.querySelector<HTMLInputElement>(".otl-tt-tick input")?.focus();
  }
}

/** What the check marks need. */
interface Picking {
  readonly picks: TeamPicks;
  readonly toggle: (side: Side, playerId: string) => void;
}

function picker(props: TradeTeamsProps): Picking {
  const { picks, league, closed } = props;
  return {
    picks,
    toggle: (side, id) => picks.toggle(side, id, league.maxPlayers, closed),
  };
}

const namesOf = (team: TradeTeamOut, ids: ReadonlySet<string>): string =>
  team.players
    .filter((p) => ids.has(p.playerId))
    .map((p) => p.name)
    .join(", ");

/** "You give Hale, you get Dunmore", or what is still to pick. */
function pickedWords(picks: TeamPicks, mine: TradeTeamOut, team: TradeTeamOut): string {
  const give = namesOf(mine, picks.mine);
  const get = namesOf(team, picks.theirs);
  if (give === "" && get === "") return "Tick who you'd give and who you'd get.";
  if (get === "") return `You give ${give}. Now tick who you'd get.`;
  if (give === "") return `You get ${get}. Now tick who you'd give.`;
  return `You give ${give}, you get ${get}`;
}

/** What is picked, in reach at the card's foot. */
function PickBar(
  props: TradeTeamsProps & { readonly team: TradeTeamOut; readonly mine: TradeTeamOut },
): JSX.Element {
  const { picks, team, mine } = props;
  const ready = picks.mine.size > 0 && picks.theirs.size > 0 && props.closed === null;
  const shown = picks.picking || picks.mine.size + picks.theirs.size > 0;
  return (
    <div class={shown ? "otl-analyze-bar otl-tt-bar" : undefined}>
      <p class="otl-tt-said" role="status">
        {picks.said}
      </p>
      {shown && (
        <>
          <p class="otl-picked">{pickedWords(picks, mine, team)}</p>
          <div class="otl-tt-bar-do">
            {ready && (
              <button
                type="button"
                class="ot-btn"
                data-kind="primary"
                onClick={() => props.onPicked(team.teamId, [...picks.mine], [...picks.theirs])}
              >
                Check it
              </button>
            )}
            <button type="button" class="ot-btn" onClick={picks.clear}>
              Clear
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function Position(props: {
  readonly position: string;
  readonly team: TradeTeamOut;
  /** Your team, beside another's; undefined on your own. */
  readonly beside: TradeTeamOut | undefined;
  readonly picking: Picking | null;
}): JSX.Element {
  const { position, team, beside, picking } = props;
  return (
    <div class="otl-posn">
      <h4>{position}</h4>
      <div class="otl-posn-sides" data-two={beside === undefined ? undefined : ""}>
        {beside !== undefined && (
          <Players of={beside} position={position} side="mine" picking={picking} />
        )}
        <Players
          of={team}
          position={position}
          side={beside === undefined ? null : "theirs"}
          picking={picking}
        />
      </div>
    </div>
  );
}

const byPoints = (a: TradePlayerOut, b: TradePlayerOut): number => b.rosPoints - a.rosPoints;

const LABEL: Record<Side, string> = { mine: "Yours", theirs: "Theirs" };

const A_POSITION: Record<string, string> = {
  QB: "quarterback",
  RB: "running back",
  WR: "wide receiver",
  TE: "tight end",
  K: "kicker",
  DEF: "defense",
};

function Players(props: {
  readonly of: TradeTeamOut;
  readonly position: string;
  /** `null` on your own team, which is beside nobody. */
  readonly side: Side | null;
  readonly picking: Picking | null;
}): JSX.Element {
  const { side, picking } = props;
  const players = props.of.players.filter((p) => p.position === props.position).sort(byPoints);
  return (
    <div>
      {side !== null && <p class="otl-fig-under">{LABEL[side]}</p>}
      {players.length === 0 && <p class="otl-team-sub">–</p>}
      <ul class="otl-posn-list" data-side={side ?? undefined}>
        {players.map((p) => (
          <li key={p.playerId} class="ot-taps">
            {side !== null && picking !== null && <Pick player={p} side={side} picking={picking} />}
            <Tap player={p} size="s" alone pic={<Pic player={p} size="s" />} />
            <span class="otl-posn-who">
              <TapName player={p} beside />
            </span>
            <span class="otl-posn-pts">{p.unrated === true ? "–" : p.rosPoints.toFixed(0)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** His check mark: a second target in the row, beside the name that opens him. */
function Pick(props: {
  readonly player: TradePlayerOut;
  readonly side: Side;
  readonly picking: Picking;
}): JSX.Element {
  const { player, side, picking } = props;
  const position = A_POSITION[player.position ?? ""] ?? player.position;
  const whose = side === "mine" ? "your team" : "their team";
  return (
    <label class="otl-tt-tick">
      <input
        type="checkbox"
        checked={picking.picks[side].has(player.playerId)}
        aria-label={`Pick ${player.name}, ${position}, ${whose}`}
        onChange={(event) => {
          // The box shows what is picked, so it is put back until the pick is taken.
          event.currentTarget.checked = picking.picks[side].has(player.playerId);
          picking.toggle(side, player.playerId);
        }}
      />
    </label>
  );
}
