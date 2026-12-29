/**
 * Lineup regret: the points each team left on its bench, week by week. A team's best
 * lineup in hindsight (the same players it held, started to the real league's slots)
 * against the lineup it really started, plus the wins that gap cost.
 */
import { Fragment, type ComponentChildren, type JSX } from "preact";
import { Tap, TapName } from "../player/Tap";

import type { RegretBlunderOut, RegretOut, RegretPlayerOut, RegretTeamOut } from "../core/api.gen";
import { TeamDisc } from "../site/TeamDisc";
import { Icon } from "../site/Icon";
import { More } from "./More";
import { plural } from "./plural";
import { YourLead, YourWeeks } from "./RegretYours";
import { ShowAll } from "./ShowAll";
import { Figure, TeamRow } from "./TeamRow";

/** The tab's panel, given the graded card's regret (``null``: nothing scored yet). */
export function RegretPanel(props: {
  readonly regret: RegretOut | null | undefined;
  /** A team's name as the page shows it. */
  readonly label: Label;
  /** The person's own team, where the league says which it is. */
  readonly mine?: number | null | undefined;
}): JSX.Element {
  const { regret } = props;
  if (regret?.bestBall === true) {
    return (
      <p class="ots-status">
        Best ball: Sleeper counts your best lineup by itself, so lineup regret doesn't apply here.
      </p>
    );
  }
  if (regret === null || regret === undefined || regret.teams.length === 0) {
    return <p class="ots-status">No lineups to compare yet: no week has been scored.</p>;
  }
  return <RegretView regret={regret} label={props.label} mine={props.mine} />;
}

type Label = (team: number) => string;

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

function RegretView(props: {
  readonly regret: RegretOut;
  readonly label: Label;
  readonly mine?: number | null | undefined;
}): JSX.Element {
  const { regret, label } = props;
  const mine = regret.teams.find((t) => t.team === props.mine);
  return (
    <div class="otl-page" data-cols="">
      <Worst regret={regret} label={label} mine={mine} />
      <div class="otl-col">
        <Leaderboard regret={regret} label={label} />
      </div>
      <div class="otl-col">
        <Blunders regret={regret} label={label} mine={mine} />
      </div>
      <WeekGrid regret={regret} label={label} />
    </div>
  );
}

function BlunderList(props: {
  readonly blunders: readonly RegretBlunderOut[];
  readonly label: Label;
}): JSX.Element {
  return (
    <ShowAll items={props.blunders} what="weeks" first={3}>
      {(shown) => (
        <ol class="otl-teams">
          {shown.map((b, index) => (
            <BlunderItem key={index} blunder={b} label={props.label} />
          ))}
        </ol>
      )}
    </ShowAll>
  );
}

/** The costliest weeks: yours first where the team is known. */
function Blunders(props: {
  readonly regret: RegretOut;
  readonly label: Label;
  readonly mine: RegretTeamOut | undefined;
}): JSX.Element {
  const { regret, label, mine } = props;
  const yours = regret.blunders.filter((b) => b.team === mine?.team);
  const others = regret.blunders.filter((b) => b.team !== mine?.team);
  return (
    <section class="ots-card" aria-labelledby="otb-blunders-title">
      <h2 id="otb-blunders-title">Costliest weeks</h2>
      {mine !== undefined && (
        <>
          <h3 class="otl-group">Yours</h3>
          {yours.length === 0 ? (
            <YourWeeks regret={regret} mine={mine} />
          ) : (
            <BlunderList blunders={yours} label={label} />
          )}
          {others.length > 0 && <h3 class="otl-group">The league's</h3>}
        </>
      )}
      {regret.blunders.length === 0
        ? mine === undefined && <p>Every lineup was the best one. Nothing to show.</p>
        : others.length > 0 && <BlunderList blunders={others} label={label} />}
    </section>
  );
}

/** Your own team first where it is known; else the team that left the most. */
function Worst(props: {
  readonly regret: RegretOut;
  readonly label: Label;
  readonly mine: RegretTeamOut | undefined;
}): JSX.Element {
  const { regret, label, mine } = props;
  const worst = regret.teams[0] as RegretTeamOut;
  return (
    <section class="ots-card otl-leadcard otl-wide" aria-labelledby="otb-title">
      <h2 id="otb-title" data-page-heading>
        Points left on the bench
      </h2>
      {mine === undefined ? (
        <div class="otl-half-team">
          <TeamDisc team={worst.team} name={label(worst.team)} size="l" />
          <span class="otl-team-words">
            <span class="otl-kicker">Left the most</span>
            <strong class="otl-team-name">{label(worst.team)}</strong>
          </span>
          <Figure under={`pts in ${plural(regret.weeks, "week")}`}>
            {worst.regret.toFixed(1)}
          </Figure>
        </div>
      ) : (
        <YourLead regret={regret} mine={mine} label={label} />
      )}
      {regret.opponentsKnown && <p class="otb-lead">{lead(regret)}</p>}
    </section>
  );
}

function lead(regret: RegretOut): string {
  const lost = regret.teams.reduce((n, t) => n + t.winsLost, 0);
  if (lost === 0) return `No team lost a game it could have won with its best lineup.`;
  const what = lost === 1 ? "loss would have been a win" : "losses would have been wins";
  return `Across the league, ${lost} ${what} with the best lineup.`;
}

function Leaderboard(props: { readonly regret: RegretOut; readonly label: Label }): JSX.Element {
  const { regret, label } = props;
  const most = Math.max(...regret.teams.map((t) => t.regret), 1);
  return (
    <section class="ots-card" aria-labelledby="otb-teams-title">
      <h2 id="otb-teams-title">Every team, most first</h2>
      <ol class="otl-teams">
        {regret.teams.map((team) => (
          <li key={team.team}>
            <TeamRow
              team={team.team}
              name={label(team.team)}
              right={
                <Figure under={`${perWeek(team).toFixed(1)} a week`}>
                  {team.regret.toFixed(1)}
                </Figure>
              }
            >
              <span class="otl-meter">
                <span style={{ width: `${(team.regret / most) * 100}%` }} />
              </span>
              <span class="otl-team-sub">
                <span class="otl-whole">{efficiency(team)}% of best lineup</span>
                {regret.opponentsKnown && (
                  <span class="otl-whole">
                    {" "}
                    · {team.winsLost} lost {team.winsLost === 1 ? "win" : "wins"}
                  </span>
                )}
              </span>
            </TeamRow>
          </li>
        ))}
      </ol>
    </section>
  );
}

function WeekGrid(props: { readonly regret: RegretOut; readonly label: Label }): JSX.Element {
  const { regret, label } = props;
  const teams = regret.teams;
  const weeks = [...new Set(teams.flatMap((t) => t.weeks.map((w) => w.week)))].sort(
    (a, b) => a - b,
  );
  const worstCell = Math.max(...teams.flatMap((t) => t.weeks.map((w) => w.regret)), 1);
  return (
    <section class="ots-card otl-wide" aria-labelledby="otb-weeks-title">
      <h2 id="otb-weeks-title">Week by week</h2>
      <div
        class="otb-scroll"
        // Wider than a phone: a keyboard user must be able to focus it to scroll it.
        tabIndex={0}
        role="region"
        aria-label="Points left on the bench, by team and week"
      >
        <table class="otb-grid">
          <caption class="otl-sr">Points left on the bench, by team and week</caption>
          <thead>
            <tr>
              <th scope="col">
                <span class="otb-team-head">Team</span>
              </th>
              {weeks.map((w) => (
                <th key={w} scope="col">
                  {w}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {teams.map((team) => (
              <GridRow key={team.team} team={team} weeks={weeks} worst={worstCell} label={label} />
            ))}
          </tbody>
        </table>
      </div>
      <p class="otl-note">
        Redder is more points left on the bench that week.
        {regret.opponentsKnown
          ? " An outline marks a week the best lineup would have won."
          : ""}{" "}
        Hindsight, and generous: it ignores that a game locks at kickoff and that nobody knows who
        will score. Weeks before the playoffs only.
      </p>
      <ExactPoints teams={teams} label={label} />
    </section>
  );
}

/** The grid's exact numbers as text, for a phone, where nothing can be hovered. */
function ExactPoints(props: {
  readonly teams: readonly RegretTeamOut[];
  readonly label: Label;
}): JSX.Element {
  return (
    <More label="Exact points">
      <ul class="otl-teams">
        {props.teams.map((team) => (
          <li key={team.team}>
            <TeamRow team={team.team} name={props.label(team.team)} size="s">
              <span class="otl-team-sub">
                {team.weeks
                  .map(
                    (w) =>
                      `Week ${w.week}: ${w.regret.toFixed(1)}${w.lostWin ? " (cost a win)" : ""}`,
                  )
                  .join(" · ")}
              </span>
            </TeamRow>
          </li>
        ))}
      </ul>
    </More>
  );
}

function GridRow(props: {
  readonly team: RegretTeamOut;
  readonly weeks: readonly number[];
  readonly worst: number;
  readonly label: Label;
}): JSX.Element {
  const { team, weeks, worst, label } = props;
  const byWeek = new Map(team.weeks.map((w) => [w.week, w]));
  return (
    <tr>
      <th scope="row">
        <span class="otl-cell-team">
          <TeamDisc team={team.team} name={label(team.team)} size="s" />
          <span class="otb-team">{label(team.team)}</span>
        </span>
      </th>
      {weeks.map((w) => {
        const cell = byWeek.get(w);
        if (cell === undefined) return <td key={w} class="otb-empty" />;
        // At most 42% red, so the numbers keep 4.5:1 contrast on the strongest cell.
        const shade = Math.round(4 + 38 * heat(cell.regret, worst));
        const note = cell.lostWin ? ", cost a win" : "";
        return (
          <td
            key={w}
            class={cell.lostWin ? "otb-cell otb-lost" : "otb-cell"}
            style={{
              backgroundColor: `color-mix(in srgb, var(--ot-loss) ${shade}%, var(--ot-heat-ground))`,
            }}
            title={`${label(team.team)}, week ${w}: ${cell.regret.toFixed(1)} left on the bench (${cell.actual.toFixed(1)} of ${cell.best.toFixed(1)})${note}`}
          >
            <span aria-hidden="true">{cell.regret < 0.5 ? "·" : Math.round(cell.regret)}</span>
            <span class="otl-sr">{`${cell.regret.toFixed(1)} points${note}`}</span>
          </td>
        );
      })}
    </tr>
  );
}

/** "Justin Herbert 27.9" from a server that sent words only: a face without a picture. */
function fromWords(words: string): RegretPlayerOut {
  const [, name = words, points = "0"] = /^(.*) (-?[\d.]+)$/.exec(words) ?? [];
  return { playerId: "", name, points: Number(points), position: null, team: null };
}

/** "Herbert", "St. Brown", "Walker III"; a defense by its nickname, "Lions". */
export function familyName(name: string, position: string | null): string {
  const words = name.trim().split(/\s+/);
  // The server's stand-in for a player it has no name for: "player" alone says nothing.
  if (words.length === 1 || name === "Unknown player") return name;
  return position === "DEF" ? (words.at(-1) ?? name) : words.slice(1).join(" ");
}

/** The most faces a side of a costly week shows; the fold has the rest. */
const FACES = 2;

/** One side of a costly week: who sat, or who played in their place. */
function WeekFaces(props: {
  readonly word: string;
  readonly players: readonly RegretPlayerOut[];
}): JSX.Element {
  return (
    <div class="otb-side">
      <span class="otl-kicker">{props.word}</span>
      <ul class="otb-faces">
        {props.players.slice(0, FACES).map((player, at) => (
          <li key={`${at} ${player.name}`} class="ot-taps">
            <Tap player={player} />
            <span class="otb-name" title={player.name}>
              {familyName(player.name, player.position)}
            </span>{" "}
            <span class="otb-points">{player.points.toFixed(1)}</span>
          </li>
        ))}
        {props.players.length === 0 && <li class="otb-nobody">Nobody</li>}
      </ul>
    </div>
  );
}

const listed = (players: readonly RegretPlayerOut[]): ComponentChildren =>
  players.map((p, i) => (
    <Fragment key={`${i} ${p.name}`}>
      {i > 0 && ", "}
      <TapName player={p} /> {p.points.toFixed(1)}
    </Fragment>
  ));

function BlunderItem(props: {
  readonly blunder: RegretBlunderOut;
  readonly label: Label;
}): JSX.Element {
  const { blunder, label } = props;
  const sat = blunder.benchedPlayers ?? blunder.benched.map(fromWords);
  const played = blunder.startedPlayers ?? blunder.started.map(fromWords);
  return (
    <li class="otb-week">
      <div class="otb-head">
        <TeamRow
          team={blunder.team}
          name={label(blunder.team)}
          size="s"
          right={<Figure under="pts lost">{blunder.regret.toFixed(1)}</Figure>}
        >
          <span class="otl-team-sub">
            Week {blunder.week}
            {blunder.lostWin && <span class="otb-cost">Cost a win</span>}
          </span>
        </TeamRow>
      </div>
      <div class="otb-swap">
        <WeekFaces word="Sat" players={sat} />
        <span class="otb-arrow">
          <Icon name="chevron-right" size={20} />
        </span>
        <WeekFaces word="Played" players={played} />
      </div>
      {(sat.length > FACES || played.length > FACES) && (
        <More label="Everyone in this swap">
          <p class="otl-note">Sat: {listed(sat)}.</p>
          <p class="otl-note">Played: {played.length > 0 ? listed(played) : "nobody"}.</p>
        </More>
      )}
    </li>
  );
}
