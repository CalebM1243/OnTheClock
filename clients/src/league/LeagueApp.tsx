/**
 * The waiver page: pick a Sleeper league and your username, then see this week's best
 * adds (with the drop and a FAAB bid), your expected lineup, and how old the
 * projections behind it are. Read-only: it never touches the league.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { WaiverAdvice, WaiverMove, WaiverPlayer, WaiverTrend } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Logo } from "../ui/Panel";
import {
  ageText,
  leagueIdFromInput,
  loadAdvice,
  loadChoice,
  saveChoice,
  validUsername,
  type LeagueChoice,
  type LeagueFetch,
  type Loaded,
} from "./load";

export interface LeagueAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly now: () => number;
}

export function LeagueApp(props: LeagueAppProps): JSX.Element {
  const { serverUrl, storage, fetch, now } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [choice, setChoice] = useState<LeagueChoice | null>(() => loadChoice(storage));
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (choice === null) return undefined;
    let live = true;
    setLoaded(null);
    void loadAdvice(fetch, serverUrl, token, choice.leagueId, choice.username).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, choice, attempt]);

  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setAttempt((n) => n + 1);
  };
  const choose = (next: LeagueChoice): void => {
    saveChoice(storage, next);
    setChoice(next);
    setAttempt((n) => n + 1);
  };
  const retry = (): void => setAttempt((n) => n + 1);

  return (
    <div class="ots-frame">
      <header class="ots-header">
        <h1>
          <Logo size={26} /> OnTheClock <span>waivers</span>
        </h1>
        <a href="../">Open the draft panel</a>
      </header>
      <LeagueForm choice={choice} onChoose={choose} />
      {choice !== null && <Body loaded={loaded} now={now()} onKey={useKey} onRetry={retry} />}
    </div>
  );
}

function LeagueForm(props: {
  readonly choice: LeagueChoice | null;
  readonly onChoose: (choice: LeagueChoice) => void;
}): JSX.Element {
  const [league, setLeague] = useState(props.choice?.leagueId ?? "");
  const [user, setUser] = useState(props.choice?.username ?? "");
  const [problem, setProblem] = useState("");
  return (
    <form
      class="otl-form"
      onSubmit={(event) => {
        event.preventDefault();
        const leagueId = leagueIdFromInput(league);
        if (leagueId === null) {
          setProblem("Paste a Sleeper league link or its number.");
        } else if (!validUsername(user)) {
          setProblem("Enter your Sleeper username.");
        } else {
          setProblem("");
          props.onChoose({ leagueId, username: user.trim() });
        }
      }}
    >
      <label>
        Sleeper league link or ID
        <input
          inputMode="url"
          autocomplete="off"
          maxLength={200}
          value={league}
          onInput={(event) => setLeague((event.target as HTMLInputElement).value)}
        />
      </label>
      <label>
        Your Sleeper username
        <input
          autocomplete="username"
          maxLength={40}
          value={user}
          onInput={(event) => setUser((event.target as HTMLInputElement).value)}
        />
      </label>
      <button type="submit">Show waiver moves</button>
      {problem !== "" && (
        <p class="otd-problem" role="alert">
          {problem}
        </p>
      )}
    </form>
  );
}

function Body(props: {
  readonly loaded: Loaded | null;
  readonly now: number;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <p class="ots-status">Reading your league…</p>;
  if (loaded.kind === "ok")
    return <AdviceView advice={loaded.advice} now={props.now} onRefresh={props.onRetry} />;
  if (loaded.kind === "needs-key")
    return <KeyForm wrongKey={loaded.wrongKey} onKey={props.onKey} />;
  return (
    <div class="ots-status">
      <p class="otd-problem" role="alert">
        {loaded.message}
      </p>
      <button type="button" onClick={props.onRetry}>
        Try again
      </button>
    </div>
  );
}

export function AdviceView(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  readonly onRefresh: () => void;
}): JSX.Element {
  const { advice } = props;
  const age = ageText(advice.projectionsAt, props.now);
  const starters = new Set(advice.starters);
  return (
    <>
      <section class="ots-card" aria-labelledby="otl-moves-title">
        <h2 id="otl-moves-title">Week {advice.week} waiver moves</h2>
        <p class="otl-age">
          {age === "" ? "Projection age unknown." : `Projections ${age}.`}
          {advice.budgetLeft !== null && ` FAAB left: $${advice.budgetLeft}.`}{" "}
          <button type="button" class="otl-refresh" onClick={props.onRefresh}>
            Refresh
          </button>
        </p>
        {advice.moves.length === 0 ? (
          <p>No add beats your roster by enough to be worth a claim this week.</p>
        ) : (
          <ol class="otl-moves">
            {advice.moves.map((move) => (
              <MoveItem key={move.add.playerId} move={move} />
            ))}
          </ol>
        )}
        <p class="otl-note">
          Moves come from projected points over the next few weeks. They are still being tested
          against real managers' waiver moves, and this page never makes a claim for you. Check the
          news before you claim: a role can change overnight.
        </p>
      </section>
      <TrendingSection advice={advice} now={props.now} />
      <section class="ots-card" aria-labelledby="otl-roster-title">
        <h2 id="otl-roster-title">Your roster this week</h2>
        <table class="otl-table">
          <thead>
            <tr>
              <th scope="col">Player</th>
              <th scope="col">Pos</th>
              <th scope="col">Projected</th>
              <th scope="col">Lineup</th>
            </tr>
          </thead>
          <tbody>
            {advice.roster.map((player) => (
              <tr key={player.playerId}>
                <td>
                  <PlayerName player={player} />
                </td>
                <td>{player.position ?? "?"}</td>
                <td class="num">{player.projected.toFixed(1)}</td>
                <td>{starters.has(player.playerId) ? "Start" : "Bench"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}

/** The helper's smallest move worth a claim (`Helper.min_gain` on the server). */
export const MIN_GAIN = 2;

function TrendingSection(props: { readonly advice: WaiverAdvice; readonly now: number }) {
  const { advice } = props;
  if (advice.trendingAt === null) return null;
  const age = ageText(advice.trendingAt, props.now);
  return (
    <section class="ots-card" aria-labelledby="otl-trend-title">
      <h2 id="otl-trend-title">Trending on Sleeper, free in your league</h2>
      {advice.trending.length === 0 ? (
        <p>None of the players most added across Sleeper today is free here.</p>
      ) : (
        <ol class="otl-moves">
          {advice.trending.map((trend) => (
            <TrendItem key={trend.player.playerId} trend={trend} />
          ))}
        </ol>
      )}
      <p class="otl-note">
        A fast-rising add count is often the first sign of news (an injury ahead of him, a new
        role). Trending data from Sleeper{age === "" ? "" : `, ${age}`}.
      </p>
    </section>
  );
}

export function trendWorth(trend: WaiverTrend): string {
  const drop = trend.drop === null ? "" : `, dropping ${playerLabel(trend.drop)}`;
  if (trend.gain <= 0) return "Wouldn't improve your lineup";
  const points = `+${trend.gain.toFixed(1)} pts for you${drop}`;
  return trend.gain < MIN_GAIN ? `${points}: not worth a claim yet` : points;
}

function TrendItem(props: { readonly trend: WaiverTrend }): JSX.Element {
  const { trend } = props;
  return (
    <li class="otl-move">
      <strong>
        <PlayerName player={trend.player} />
      </strong>
      <span class="otl-gain">{trend.adds.toLocaleString("en-US")} adds</span>
      <span class="otl-why">{trendWorth(trend)}</span>
    </li>
  );
}

function MoveItem(props: { readonly move: WaiverMove }): JSX.Element {
  const { move } = props;
  return (
    <li class="otl-move">
      <strong>
        Add <PlayerName player={move.add} />
      </strong>
      <span class="otl-gain">+{move.gain.toFixed(1)} pts</span>
      <span class="otl-why">
        {move.drop === null ? "Into an open spot" : `Drop ${playerLabel(move.drop)}`}
        {move.bid !== null && ` · bid $${move.bid}`}
      </span>
    </li>
  );
}

function PlayerName(props: { readonly player: WaiverPlayer }): JSX.Element {
  const { player } = props;
  return (
    <>
      {playerLabel(player)}
      {player.injury !== null && <span class="otl-hurt"> ({player.injury})</span>}
    </>
  );
}

export function playerLabel(player: WaiverPlayer): string {
  const where = [player.position, player.team].filter((part) => part !== null).join(", ");
  return where === "" ? player.name : `${player.name} (${where})`;
}

function KeyForm(props: {
  readonly wrongKey: boolean;
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const [value, setValue] = useState("");
  return (
    <form
      class="otd-setup"
      onSubmit={(event) => {
        event.preventDefault();
        const key = value.trim();
        if (key !== "") props.onKey(key);
      }}
    >
      <p>Waiver advice is open to invited users. Enter your access key.</p>
      <label>
        Access key
        <input
          type="password"
          autocomplete="off"
          maxLength={512}
          value={value}
          onInput={(event) => setValue((event.target as HTMLInputElement).value)}
        />
      </label>
      {props.wrongKey && (
        <p class="otd-problem" role="alert">
          That key didn't work.
        </p>
      )}
      <button type="submit">Show waiver moves</button>
    </form>
  );
}
