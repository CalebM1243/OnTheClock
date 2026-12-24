/**
 * Manager profiles: one card per team with how its manager played the trade market,
 * the waiver wire and the lineup this season. Read from the same graded card as the
 * Trades tab; teams are labelled by their team name, never by an account.
 */
import type { JSX } from "preact";

import type { ManagerProfileOut } from "../core/api.gen";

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
  if (profiles.length === 0) {
    return (
      <p class="ots-status">
        No manager profiles yet: a league needs a played week, and ESPN leagues need the extension
        to read it first.
      </p>
    );
  }
  return (
    <>
      <ul class="otl-profiles" aria-label="Managers">
        {profiles.map((p, i) => (
          <li key={p.team} class="ots-card otl-profile">
            <h2 {...(i === 0 ? { "data-page-heading": "" } : {})}>{label(p.team)}</h2>
            <p class="otl-badges">
              {p.badges.map((code) => {
                const badge = BADGES[code];
                return badge === undefined ? null : (
                  <span key={code} class="otl-badge" title={badge.why}>
                    {badge.label}
                  </span>
                );
              })}
            </p>
            <dl class="otl-stats">
              <dt>Trades</dt>
              <dd>{p.trades === 0 ? "None" : `${p.trades}, ${signed(p.tradeNet)} pts net`}</dd>
              <dt>Pickups</dt>
              <dd>
                {p.pickups === 0
                  ? "None"
                  : `${p.pickups}, ${p.pickupHits} added points (${percent(p.hitRate ?? 0)})`}
              </dd>
              <dt>Lineups</dt>
              <dd>
                {p.lineupEfficiency === null
                  ? "Not known"
                  : `${percent(p.lineupEfficiency)} of the best lineup, ${p.benchPoints.toFixed(0)} pts left on the bench`}
              </dd>
              <dt>Biggest drop regret</dt>
              <dd>
                {p.dropRegret === null
                  ? "None"
                  : `${p.dropRegret.player}, ${p.dropRegret.points.toFixed(0)} pts for others`}
              </dd>
            </dl>
          </li>
        ))}
      </ul>
      <p class="otl-note">
        A pickup counts as added points when the lineup a manager could have set (starters picked by
        their season average, paid their real points that week) scored more with him than without.
        Badges go only to a clear leader; a tie earns none. Lineup accuracy is points started over
        the points of the best lineup the roster allowed that week.
      </p>
    </>
  );
}
