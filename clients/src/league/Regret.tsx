/**
 * Lineup regret: the points each team left on its bench, week by week. A team's best
 * lineup in hindsight (the same players it held, started to the real league's slots)
 * against the lineup it really started, plus the wins that gap cost.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { RegretBlunderOut, RegretOut, RegretTeamOut } from "../core/api.gen";
import { loadTransactions, type LeagueFetch, type LoadedCard, type Platform } from "./load";

export interface RegretProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
}

export function Regret(props: RegretProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId } = props;
  const [loaded, setLoaded] = useState<LoadedCard | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadTransactions(fetch, serverUrl, token, platform, leagueId).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  if (loaded === null) return <p class="ots-status">Checking every lineup…</p>;
  if (loaded.kind === "needs-key") {
    return (
      <p class="otd-problem" role="alert">
        Enter your access key on the Waivers tab first.
      </p>
    );
  }
  if (loaded.kind === "problem") {
    return (
      <div class="ots-status">
        <p class="otd-problem" role="alert">
          {loaded.message}
        </p>
        <button type="button" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      </div>
    );
  }
  const { regret } = loaded.card;
  if (regret === null || regret.teams.length === 0) {
    return <p class="ots-status">No lineups to compare yet: no week has been scored.</p>;
  }
  return <RegretView regret={regret} />;
}

export function teamLabel(team: number): string {
  return `Team ${team}`;
}

/** The share of the best lineup's points the team really scored, as a whole percent. */
export function efficiency(team: Pick<RegretTeamOut, "actual" | "best">): number {
  return team.best <= 0 ? 100 : Math.round((team.actual / team.best) * 100);
}

export function perWeek(team: RegretTeamOut): number {
  return team.weeks.length === 0 ? 0 : team.regret / team.weeks.length;
}

/** 0 for no regret up to 1 for the league's worst team-week: the heat of a cell. */
export function heat(value: number, worst: number): number {
  return worst <= 0 ? 0 : Math.min(1, Math.max(0, value / worst));
}

function RegretView(props: { readonly regret: RegretOut }): JSX.Element {
  const { regret } = props;
  return (
    <>
      <Leaderboard regret={regret} />
      <WeekGrid regret={regret} />
      <section class="ots-card" aria-labelledby="otr-blunders-title">
        <h2 id="otr-blunders-title">Costliest weeks</h2>
        {regret.blunders.length === 0 ? (
          <p>Every lineup was the best one. Nothing to show.</p>
        ) : (
          <ol class="otl-moves">
            {regret.blunders.map((b, index) => (
              <BlunderItem key={index} blunder={b} />
            ))}
          </ol>
        )}
        <p class="otl-note">
          Hindsight, and generous: it ignores that a game locks at kickoff and that nobody knows who
          will score. Weeks before the playoffs only.
        </p>
      </section>
    </>
  );
}

function lead(regret: RegretOut): string {
  const worst = regret.teams[0] as RegretTeamOut;
  const head = `${teamLabel(worst.team)} left the most on its bench: ${worst.regret.toFixed(1)} points over ${regret.weeks} weeks.`;
  if (!regret.opponentsKnown) return head;
  const lost = regret.teams.reduce((n, t) => n + t.winsLost, 0);
  if (lost === 0) return `${head} No team lost a game it could have won with its best lineup.`;
  const what = lost === 1 ? "loss would have been a win" : "losses would have been wins";
  return `${head} Across the league, ${lost} ${what} with the best lineup.`;
}

function Leaderboard(props: { readonly regret: RegretOut }): JSX.Element {
  const { regret } = props;
  const most = Math.max(...regret.teams.map((t) => t.regret), 1);
  return (
    <section class="ots-card" aria-labelledby="otr-title">
      <h2 id="otr-title">Points left on the bench</h2>
      <p class="otr-lead">{lead(regret)}</p>
      <ol class="otr-board">
        {regret.teams.map((team) => (
          <li key={team.team} class="otr-row">
            <span class="otr-name">{teamLabel(team.team)}</span>
            <span class="otr-bar" aria-hidden="true">
              <span class="otr-fill" style={{ width: `${(team.regret / most) * 100}%` }} />
            </span>
            <span class="otr-num">{team.regret.toFixed(1)} pts</span>
            <span class="otr-sub">
              {efficiency(team)}% of its best lineup · {perWeek(team).toFixed(1)} a week
              {regret.opponentsKnown
                ? ` · ${team.winsLost} lost ${team.winsLost === 1 ? "win" : "wins"}`
                : ""}
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

function WeekGrid(props: { readonly regret: RegretOut }): JSX.Element {
  const { regret } = props;
  const teams = regret.teams;
  const weeks = [...new Set(teams.flatMap((t) => t.weeks.map((w) => w.week)))].sort(
    (a, b) => a - b,
  );
  const worstCell = Math.max(...teams.flatMap((t) => t.weeks.map((w) => w.regret)), 1);
  return (
    <section class="ots-card" aria-labelledby="otr-weeks-title">
      <h2 id="otr-weeks-title">Week by week</h2>
      <div class="otr-scroll">
        <table class="otr-grid">
          <thead>
            <tr>
              <th scope="col">Team</th>
              {weeks.map((w) => (
                <th key={w} scope="col">
                  {w}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {teams.map((team) => (
              <GridRow key={team.team} team={team} weeks={weeks} worst={worstCell} />
            ))}
          </tbody>
        </table>
      </div>
      <p class="otl-note">
        Darker is more points left on the bench that week.
        {regret.opponentsKnown
          ? " A white outline marks a week the best lineup would have won."
          : ""}
      </p>
    </section>
  );
}

function GridRow(props: {
  readonly team: RegretTeamOut;
  readonly weeks: readonly number[];
  readonly worst: number;
}): JSX.Element {
  const { team, weeks, worst } = props;
  const byWeek = new Map(team.weeks.map((w) => [w.week, w]));
  return (
    <tr>
      <th scope="row">{teamLabel(team.team)}</th>
      {weeks.map((w) => {
        const cell = byWeek.get(w);
        if (cell === undefined) return <td key={w} class="otr-empty" />;
        const shade = (0.08 + 0.72 * heat(cell.regret, worst)).toFixed(2);
        const note = cell.lostWin ? ", cost a win" : "";
        return (
          <td
            key={w}
            class={cell.lostWin ? "otr-cell otr-lost" : "otr-cell"}
            style={{ backgroundColor: `rgba(214, 140, 26, ${shade})` }}
            title={`${teamLabel(team.team)}, week ${w}: ${cell.regret.toFixed(1)} left on the bench (${cell.actual.toFixed(1)} of ${cell.best.toFixed(1)})${note}`}
          >
            {cell.regret < 0.5 ? "·" : Math.round(cell.regret)}
          </td>
        );
      })}
    </tr>
  );
}

function BlunderItem(props: { readonly blunder: RegretBlunderOut }): JSX.Element {
  const { blunder } = props;
  return (
    <li class="otl-move">
      <strong>
        {teamLabel(blunder.team)} · week {blunder.week}
        {blunder.lostWin ? " · cost a win" : ""}
      </strong>
      <span class="otl-gain">{blunder.regret.toFixed(1)} pts</span>
      <span class="otl-why">Sat: {blunder.benched.join(", ")}</span>
      <span class="otl-why">Started instead: {blunder.started.join(", ") || "nobody"}</span>
    </li>
  );
}
