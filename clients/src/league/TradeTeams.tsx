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
import { Tap } from "../player/Tap";
import { ProblemRow } from "../site/Problem";
import { TeamDisc } from "../site/TeamDisc";
import type { LeagueFetch, Platform } from "./load";
import { Loading } from "./Loading";
import { Pic } from "./pics";
import { useStrengths } from "./Strengths";
import { teamNumber } from "./TradePieces";
import { WANTED, type Wanted } from "./TradeWants";

export interface TradeTeamsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly league: TradeLeagueOut;
  readonly onCheck: (teamId: string) => void;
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
  const [opened, setOpened] = useState<string | null>(null);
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
                onOpen={() => setOpened(t.teamId === opened ? null : t.teamId)}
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
        <Position key={c} position={c} team={team} beside={beside} />
      ))}
      <p class="otl-fig-under">Points: expected over the weeks left.</p>
      {!team.mine && (
        <div class="otl-idea-do">
          <button
            type="button"
            class="ot-btn"
            data-kind="primary"
            onClick={() => props.onCheck(team.teamId)}
          >
            Check a trade with them
          </button>
          {props.onFind !== null && (
            <button type="button" class="ot-btn" onClick={() => props.onFind?.(wanted)}>
              {wanted === null ? "Find a trade" : `Find a trade for ${A_PLAYER[wanted]}`}
            </button>
          )}
        </div>
      )}
    </section>
  );
}

function Position(props: {
  readonly position: string;
  readonly team: TradeTeamOut;
  /** Your team, beside another's; undefined on your own. */
  readonly beside: TradeTeamOut | undefined;
}): JSX.Element {
  const { position, team, beside } = props;
  return (
    <div class="otl-posn">
      <h4>{position}</h4>
      <div class="otl-posn-sides" data-two={beside === undefined ? undefined : ""}>
        <Players of={team} position={position} label={beside === undefined ? null : "Theirs"} />
        {beside !== undefined && <Players of={beside} position={position} label="Yours" />}
      </div>
    </div>
  );
}

const byPoints = (a: TradePlayerOut, b: TradePlayerOut): number => b.rosPoints - a.rosPoints;

function Players(props: {
  readonly of: TradeTeamOut;
  readonly position: string;
  readonly label: string | null;
}): JSX.Element {
  const players = props.of.players.filter((p) => p.position === props.position).sort(byPoints);
  return (
    <div>
      {props.label !== null && <p class="otl-fig-under">{props.label}</p>}
      {players.length === 0 && <p class="otl-team-sub">–</p>}
      <ul class="otl-posn-list">
        {players.map((p) => (
          <li key={p.playerId} class="ot-taps">
            <Tap player={p} size="s" alone pic={<Pic player={p} size="s" />} />
            <span class="otl-posn-who">{p.name}</span>
            <span class="otl-posn-pts">{p.unrated === true ? "–" : p.rosPoints.toFixed(0)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
