/**
 * Manager profiles: one card per team with how its manager played the trade market,
 * the waiver wire and the lineup this season. Read from the same graded card as the
 * Trades tab; teams are labelled by their team name, never by an account.
 */
import type { JSX } from "preact";

import type { ManagerProfileOut } from "../core/api.gen";
import { TeamDisc } from "../site/TeamDisc";
import { More } from "./More";
import { toneOf, type Tone } from "./TeamRow";

/** Badge code (from the server) -> the words shown and what earns it. */
export const BADGES: Readonly<Record<string, { label: string; why: string }>> = {
  trader: { label: "Trade machine", why: "Made the most trades in the league." },
  trade_shark: { label: "Trade shark", why: "Trades added the most lineup points." },
  trade_victim: { label: "Fleeced", why: "Trades cost the most lineup points." },
  wire_hawk: { label: "Wire hawk", why: "Made the most waiver and free-agent pickups." },
  sniper: { label: "Waiver sniper", why: "Best share of pickups that added points." },
  sharp_lineups: {
    label: "Sharp lineups",
    why: "Started the best lineups compared with the league.",
  },
  sloppy_lineups: {
    label: "Lineup slips",
    why: "Left the most on the bench compared with the league.",
  },
  regret: { label: "Drop regret", why: "Dropped a player who then scored big for someone else." },
};

export interface ProfilesProps {
  readonly profiles: readonly ManagerProfileOut[];
  readonly label: (team: number) => string;
  /** Best ball: every lineup is the best one, so nothing is said of lineups. */
  readonly bestBall?: boolean;
}

export function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

function signed(value: number): string {
  const rounded = value.toFixed(1);
  return value > 0 ? `+${rounded}` : rounded;
}

export function Profiles(props: ProfilesProps): JSX.Element {
  const { profiles, label } = props;
  const lineups = props.bestBall !== true;
  if (profiles.length === 0) {
    return (
      <p class="ots-status">
        No manager profiles yet: a league needs a played week, and ESPN leagues need the extension
        to read it first.
      </p>
    );
  }
  return (
    <div class="otl-page">
      <ul class="otl-profiles" aria-label="Managers">
        {profiles.map((p, i) => (
          <li key={p.team} class="ots-card otl-profile">
            <Manager profile={p} name={label(p.team)} first={i === 0} lineups={lineups} />
          </li>
        ))}
      </ul>
      <More label="How these are counted">
        <p class="otl-note">
          A pickup counts as added points when the lineup a manager could have set (starters picked
          by their season average, paid their real points that week) scored more with him than
          without. Badges go only to a clear leader; a tie earns none.
          {lineups &&
            " Best lineup is points started over the points of the best lineup the roster allowed each week; benched is the difference."}
        </p>
      </More>
    </div>
  );
}

function Manager(props: {
  readonly profile: ManagerProfileOut;
  readonly name: string;
  /** The page's first heading takes focus after a jump. */
  readonly first: boolean;
  /** Whether managers set lineups here. */
  readonly lineups: boolean;
}): JSX.Element {
  const { profile: p, name } = props;
  const badges = p.badges.flatMap((code) => {
    const badge = BADGES[code];
    return badge === undefined ? [] : [{ code, ...badge }];
  });
  return (
    <>
      <div class="otl-profile-head">
        <TeamDisc team={p.team} name={name} />
        <div class="otl-team-words">
          <h2 {...(props.first ? { "data-page-heading": "" } : {})}>{name}</h2>
          {badges.length > 0 && (
            <ul class="otl-badges">
              {badges.map((badge) => (
                <li key={badge.code}>
                  <span class="otl-badge">{badge.label}</span>{" "}
                  <span class="otl-badge-why">{badge.why}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
      <dl class="otl-stats">
        <Stat
          name="Trades"
          big={String(p.trades)}
          small={p.trades === 0 ? "" : `${signed(p.tradeNet)} pts net`}
          tone={p.trades === 0 ? undefined : toneOf(p.tradeNet)}
        />
        <Stat
          name="Pickups"
          big={String(p.pickups)}
          small={p.pickups === 0 ? "" : `${p.pickupHits} added points (${percent(p.hitRate ?? 0)})`}
        />
        {props.lineups && (
          <Stat
            name="Best lineup"
            big={p.lineupEfficiency === null ? "Not known" : percent(p.lineupEfficiency)}
            small={p.lineupEfficiency === null ? "" : `${p.benchPoints.toFixed(0)} pts benched`}
          />
        )}
      </dl>
      {p.dropRegret !== null && (
        <p class="otl-regret">
          <span class="otl-kicker">Biggest drop regret</span>{" "}
          <span>{`${p.dropRegret.player}, ${p.dropRegret.points.toFixed(0)} pts for others`}</span>
        </p>
      )}
    </>
  );
}

/** One habit: its name, the number, and what the number means. */
function Stat(props: {
  readonly name: string;
  readonly big: string;
  readonly small: string;
  readonly tone?: Tone | undefined;
}): JSX.Element {
  return (
    <div>
      <dt>{props.name}</dt>
      <dd>
        <span class="otl-fig-num">{props.big}</span>{" "}
        {props.small !== "" && (
          <span class="otl-stat-small" data-tone={props.tone}>
            {props.small}
          </span>
        )}
      </dd>
    </div>
  );
}
