/** All rosters (issue #2309): every team's players side by side, to look for a trade. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { TradeLeagueOut, TradePlayerOut } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { wishTradeTeam } from "../player/trade-wish";
import { Problem } from "../site/Problem";
import { TeamDisc } from "../site/TeamDisc";
import { TeamTap } from "./TeamTap";
import { PlayerMeta } from "../ui/PlayerMeta";
import { choices, columns, hasPoints, type Choice, type Column, type Order } from "./all-rosters";
import { usernameFor } from "./load";
import { Loading } from "./Loading";
import { meta } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { PicturesFrom } from "./pics";
import { Stale } from "./Stale";
import { DEADLINE_PASSED, deadlineNotice } from "./TradeAnalyzer";
import { loadTradeLeague, type LoadedTradeLeague } from "./trade-load";
import type { LeagueTab, TabProps } from "./types";

function RostersPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return (
      <NoLeague
        leagueId={leagueId}
        platform={props.platform}
        storage={props.storage}
        token={props.token}
      />
    );
  }
  return <Rosters key={`${props.platform}/${leagueId}`} {...props} leagueId={leagueId} />;
}

function Rosters(props: TabProps & { readonly leagueId: string }): JSX.Element {
  const { fetch, serverUrl, token, platform, leagueId } = props;
  const [loaded, setLoaded] = useState<LoadedTradeLeague | null>(null);
  const [attempt, setAttempt] = useState(0);
  const username = platform === "sleeper" ? usernameFor(props.storage, leagueId) : undefined;
  useEffect(() => {
    let live = true;
    setLoaded(null);
    const user = username ?? null;
    void loadTradeLeague(fetch, serverUrl, token, platform, leagueId, user).then((got) => {
      if (live) setLoaded(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, attempt]);
  const again = (): void => setAttempt((n) => n + 1);
  if (loaded === null) return <Loading onAgain={again}>Reading the league's rosters…</Loading>;
  if (loaded.kind === "over") return <Stale message={loaded.message} over />;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "problem") {
    return <Problem page what="your league's rosters" message={loaded.message} onRetry={again} />;
  }
  return (
    <PicturesFrom platform={platform}>
      <RostersBoard {...props} league={loaded.league} />
    </PicturesFrom>
  );
}

const ORDERS: readonly (readonly [Order, string])[] = [
  ["table", "Table"],
  ["strongest", "Strongest"],
  ["name", "Name"],
];

function Chips<T extends string>(props: {
  readonly label: string;
  readonly items: readonly (readonly [T, string])[];
  readonly chosen: T;
  readonly onChoose: (value: T) => void;
  /** Kept on one line on an upright phone (all-rosters.styles.ts). */
  readonly oneRow?: boolean;
}): JSX.Element {
  return (
    <div
      class={props.oneRow ? "ot-chips otl-ros-one" : "ot-chips"}
      role="group"
      aria-label={props.label}
    >
      {props.items.map(([value, words]) => (
        <button
          key={value}
          type="button"
          aria-pressed={props.chosen === value}
          onClick={() => props.onChoose(value)}
        >
          {words}
        </button>
      ))}
    </div>
  );
}

export function RostersBoard(props: TabProps & { readonly league: TradeLeagueOut }): JSX.Element {
  const { league, onOpenTab } = props;
  const [choice, setChoice] = useState<Choice>("All");
  const [order, setOrder] = useState<Order>("table");
  const scroller = useRef<HTMLDivElement>(null);
  const points = hasPoints(league);
  const shown = columns(league, choice, order);
  const closed =
    league.tradesOff === true || deadlineNotice(league, props.now()) === DEADLINE_PASSED;
  const jump = (teamId: string): void => {
    const at = scroller.current?.querySelector<HTMLElement>(`[data-team="${teamId}"]`);
    at?.scrollIntoView?.({ behavior: "smooth", block: "nearest", inline: "start" });
    at?.querySelector<HTMLElement>("h3")?.focus({ preventScroll: true });
  };
  const trade = (teamId: string): void => {
    wishTradeTeam(teamId);
    onOpenTab?.("trade");
  };
  return (
    <section class="ots-card otl-rosters" aria-labelledby="otl-ros-title">
      <h2 id="otl-ros-title" data-page-heading>
        Every team's players
      </h2>
      <Chips
        label="Position"
        oneRow
        items={choices(league).map((c) => [c, c] as const)}
        chosen={choice}
        onChoose={setChoice}
      />
      <Chips
        label="Order of the teams"
        items={points ? ORDERS : ORDERS.filter(([o]) => o !== "strongest")}
        chosen={order}
        onChoose={setOrder}
      />
      <p class="otl-note">
        {points
          ? `Numbers are expected points over the ${league.weeksCounted} ${league.weeksCounted === 1 ? "week" : "weeks"} counted.`
          : "No weeks are left to count, so players are listed by name."}
      </p>
      <div class="otl-ros-jump" role="group" aria-label="Jump to a team">
        {shown.map(({ team }) => (
          <button
            key={team.teamId}
            type="button"
            aria-label={team.label}
            onClick={() => jump(team.teamId)}
          >
            <TeamDisc team={Number(team.teamId)} name={team.label} mine={team.mine} size="s" />
          </button>
        ))}
      </div>
      <div class="otl-ros-cols" ref={scroller}>
        {shown.map((col) => (
          <Team
            key={col.team.teamId}
            column={col}
            choice={choice}
            points={points}
            onTrade={
              closed || col.team.mine || onOpenTab === undefined
                ? undefined
                : () => trade(col.team.teamId)
            }
          />
        ))}
      </div>
    </section>
  );
}

function Team(props: {
  readonly column: Column;
  readonly choice: Choice;
  readonly points: boolean;
  readonly onTrade: (() => void) | undefined;
}): JSX.Element {
  const { team, groups, reserve, sum } = props.column;
  const head = `otl-ros-${team.teamId}`;
  return (
    <section
      class="otl-ros-team"
      data-team={team.teamId}
      data-mine={team.mine}
      aria-labelledby={head}
    >
      <header class="ot-taps">
        <TeamTap team={Number(team.teamId)} name={team.label} mine={team.mine} />
        <h3 id={head} tabIndex={-1}>
          {team.label}
          {team.mine && <span class="otl-ros-you"> (you)</span>}
        </h3>
        <span class="otl-ros-record">
          {team.record}
          {props.points && props.choice !== "All" && ` · ${sum.toFixed(0)} pts`}
        </span>
      </header>
      {groups.length === 0 && reserve.length === 0 && <p class="otl-note">Nobody here.</p>}
      {groups.map(([group, players]) => (
        <div key={group}>
          <h4>{group}</h4>
          <Players players={players} points={props.points} />
        </div>
      ))}
      {reserve.length > 0 && (
        <div class="otl-ros-ir">
          <h4>Injured reserve</h4>
          <Players players={reserve} points={props.points} />
        </div>
      )}
      {props.onTrade !== undefined && (
        <button type="button" class="ot-btn" onClick={props.onTrade}>
          Trade with this team
        </button>
      )}
    </section>
  );
}

function Players(props: {
  readonly players: readonly TradePlayerOut[];
  readonly points: boolean;
}): JSX.Element {
  return (
    <ul>
      {props.players.map((player) => (
        <li key={player.playerId} class="ot-taps">
          <Tap player={player} />
          <span class="otl-ros-who">
            <strong>{player.name}</strong> <PlayerMeta player={player} />
          </span>
          {props.points && (
            <span class="otl-ros-points">
              {player.unrated === true ? "no number" : player.rosPoints.toFixed(0)}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}

export const rostersTab: LeagueTab = {
  ...meta("rosters"),
  panel: (props) => <RostersPanel {...props} />,
};
