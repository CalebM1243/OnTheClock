/**
 * The waiver page (and the season's graded trades and pickups): pick a Sleeper league and your username, then see this week's best
 * adds (with the drop and a FAAB bid), your expected lineup, and how old the
 * projections behind it are. Read-only: it never touches the league.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { WaiverAdvice, WaiverMove, WaiverPlayer, WaiverTrend } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Logo } from "../ui/Panel";
import { PlayoffOdds } from "./PlayoffOdds";
import { Transactions } from "./Transactions";
import {
  ageText,
  leagueIdFromInput,
  loadAdvice,
  loadChoice,
  loadEspnAdvice,
  loadEspnLeagues,
  loadPlatform,
  newsWindowText,
  saveChoice,
  savePlatform,
  validUsername,
  type LeagueChoice,
  type LeagueFetch,
  type Loaded,
  type LoadedLeagues,
  type Platform,
} from "./load";

export interface LeagueAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly now: () => number;
}

export function LeagueApp(props: LeagueAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [platform, setPlatform] = useState<Platform>(() => loadPlatform(storage));
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  const [view, setView] = useState<"waivers" | "moves" | "odds">("waivers");
  const pick = (next: Platform): void => {
    savePlatform(storage, next);
    setPlatform(next);
  };
  return (
    <div class="ots-frame">
      <header class="ots-header">
        <h1>
          <Logo size={26} /> OnTheClock <span>waivers</span>
        </h1>
        <a href="../">Open the draft panel</a>
      </header>
      <div class="otl-platforms" role="group" aria-label="Platform">
        {(["sleeper", "espn"] as const).map((name) => (
          <button
            key={name}
            type="button"
            aria-pressed={platform === name}
            onClick={() => pick(name)}
          >
            {name === "sleeper" ? "Sleeper" : "ESPN"}
          </button>
        ))}
      </div>
      <div class="otl-platforms" role="group" aria-label="Section">
        <button type="button" aria-pressed={view === "waivers"} onClick={() => setView("waivers")}>
          Waivers
        </button>
        <button type="button" aria-pressed={view === "moves"} onClick={() => setView("moves")}>
          Trades and pickups
        </button>
        <button type="button" aria-pressed={view === "odds"} onClick={() => setView("odds")}>
          Playoff odds
        </button>
      </div>
      {view === "odds" ? (
        <OddsPanel {...props} platform={platform} token={token} onKey={useKey} />
      ) : view === "moves" ? (
        <MovesPanel {...props} platform={platform} token={token} onKey={useKey} />
      ) : platform === "sleeper" ? (
        <SleeperPanel {...props} token={token} onKey={useKey} />
      ) : (
        <EspnPanel {...props} token={token} onKey={useKey} />
      )}
    </div>
  );
}

/** The graded trades and pickups of the league chosen on the Waivers tab (Sleeper) or
 * the ESPN league the extension last sent. */
function MovesPanel(props: PanelProps & { readonly platform: Platform }): JSX.Element {
  const { serverUrl, storage, fetch, token, platform } = props;
  const [espnId, setEspnId] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    if (platform !== "espn") return undefined;
    let live = true;
    void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
      if (!live) return;
      const known = result.kind === "ok" ? result.leagues : [];
      const kept = storage.getItem(ESPN_CHOICE_KEY);
      setEspnId((known.find((k) => k.leagueId === kept) ?? known[0])?.leagueId ?? null);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, storage]);
  const leagueId = platform === "sleeper" ? (loadChoice(storage)?.leagueId ?? null) : espnId;
  if (leagueId === undefined) return <p class="ots-status">Looking for your ESPN leagues…</p>;
  if (leagueId === null) {
    return (
      <p class="ots-status">
        {platform === "sleeper"
          ? "Pick your Sleeper league on the Waivers tab first."
          : "No ESPN league yet: open your league on ESPN with the extension."}
      </p>
    );
  }
  return (
    <Transactions
      serverUrl={serverUrl}
      fetch={fetch}
      token={token}
      platform={platform}
      leagueId={leagueId}
      onKey={props.onKey}
    />
  );
}

/** Weekly playoff odds of the Sleeper league chosen on the Waivers tab, or of the ESPN
 * league the extension last sent. */
function OddsPanel(props: PanelProps & { readonly platform: Platform }): JSX.Element {
  const { serverUrl, storage, fetch, token, platform } = props;
  const espnId = useEspnLeagueId(props, platform);
  const choice = loadChoice(storage);
  const leagueId = platform === "sleeper" ? (choice?.leagueId ?? null) : espnId;
  if (leagueId === undefined) return <p class="ots-status">Looking for your ESPN leagues…</p>;
  if (leagueId === null) {
    return (
      <p class="ots-status">
        {platform === "sleeper"
          ? "Pick your Sleeper league on the Waivers tab first."
          : "No ESPN league yet: open your league on ESPN with the extension."}
      </p>
    );
  }
  return (
    <PlayoffOdds
      serverUrl={serverUrl}
      fetch={fetch}
      token={token}
      platform={platform}
      leagueId={leagueId}
      username={platform === "sleeper" ? (choice?.username ?? "") : ""}
      storage={storage}
    />
  );
}

/** The ESPN league to show: the one picked last, else the first the extension sent;
 * `null` when there is none, `undefined` while looking (always `null` for Sleeper). */
function useEspnLeagueId(props: PanelProps, platform: Platform): string | null | undefined {
  const { serverUrl, storage, fetch, token } = props;
  const [espnId, setEspnId] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    if (platform !== "espn") return undefined;
    let live = true;
    void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
      if (!live) return;
      const known = result.kind === "ok" ? result.leagues : [];
      const kept = storage.getItem(ESPN_CHOICE_KEY);
      setEspnId((known.find((k) => k.leagueId === kept) ?? known[0])?.leagueId ?? null);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, storage]);
  return platform === "espn" ? espnId : null;
}

interface PanelProps extends LeagueAppProps {
  readonly token: string;
  readonly onKey: (key: string) => void;
}

function SleeperPanel(props: PanelProps): JSX.Element {
  const { serverUrl, storage, fetch, now, token } = props;
  const [choice, setChoice] = useState<LeagueChoice | null>(() => loadChoice(storage));
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [attempt, setAttempt] = useState({ n: 0, refresh: false });
  const [waited, setWaited] = useState(0);

  useEffect(() => {
    if (choice === null) return undefined;
    let live = true;
    setLoaded(null);
    const { leagueId, username } = choice;
    void loadAdvice(fetch, serverUrl, token, leagueId, username, undefined, attempt.refresh).then(
      (result) => {
        if (live) setLoaded(result);
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, choice, attempt]);

  // In a news window, ask again once the server's news may have moved on: quietly
  // (what is shown stays if the new answer fails) and not while the page is hidden.
  const every = loaded?.kind === "ok" ? autoRefreshMs(loaded.advice) : null;
  useEffect(() => {
    if (choice === null || every === null) return undefined;
    let live = true;
    const timer = setTimeout(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        setWaited((n) => n + 1); // look again after another wait
        return;
      }
      void loadAdvice(fetch, serverUrl, token, choice.leagueId, choice.username).then((result) => {
        if (!live) return;
        if (result.kind === "ok") setLoaded(result);
        else setWaited((n) => n + 1);
      });
    }, every);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [fetch, serverUrl, token, choice, every, loaded, waited]);

  const choose = (next: LeagueChoice): void => {
    saveChoice(storage, next);
    setChoice(next);
    setAttempt((a) => ({ n: a.n + 1, refresh: false }));
  };
  const retry = (): void => setAttempt((a) => ({ n: a.n + 1, refresh: true }));
  return (
    <>
      <LeagueForm choice={choice} onChoose={choose} />
      {choice !== null && <Body loaded={loaded} now={now()} onKey={props.onKey} onRetry={retry} />}
    </>
  );
}

/** How long the page waits before asking again on its own: only in a news window,
 * once the server would read the news again; never more often than once a minute. */
export function autoRefreshMs(advice: WaiverAdvice): number | null {
  if (advice.newsWindow === null || advice.refreshSeconds === null) return null;
  return Math.max(60, advice.refreshSeconds) * 1000;
}

const ESPN_CHOICE_KEY = "ontheclock.league.espn.v1";

function NoEspnLeague(props: { readonly onRetry: () => void }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otl-espn-title">
      <h2 id="otl-espn-title">No ESPN league yet</h2>
      <p>
        ESPN leagues come from the OnTheClock extension: open your league on ESPN (your team, the
        league home or the free agents page) in a browser where the extension is signed in. It reads
        the league with your ESPN login and sends it here, then again every half hour while the page
        stays open.
      </p>
      <p>
        Sign in with your own account on both the extension and this page: with a shared access key,
        a phone only sees leagues sent from the same network.
      </p>
      <button type="button" class="otl-refresh" onClick={props.onRetry}>
        Look again
      </button>
    </section>
  );
}

function EspnPanel(props: PanelProps): JSX.Element {
  const { serverUrl, storage, fetch, now, token } = props;
  const [leagues, setLeagues] = useState<LoadedLeagues | null>(null);
  const [chosen, setChosen] = useState<string | null>(() => {
    const kept = storage.getItem(ESPN_CHOICE_KEY);
    return kept !== null && /^\d{1,12}$/.test(kept) ? kept : null;
  });
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    setLeagues(null);
    void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
      if (live) setLeagues(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);

  const known = leagues?.kind === "ok" ? leagues.leagues : [];
  const league = known.find((k) => k.leagueId === chosen) ?? known[0] ?? null;
  const leagueId = league?.leagueId ?? null;
  useEffect(() => {
    if (leagueId === null) return undefined;
    let live = true;
    setLoaded(null);
    void loadEspnAdvice(fetch, serverUrl, token, leagueId).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, leagueId, attempt]);

  const retry = (): void => setAttempt((n) => n + 1);
  if (leagues === null) return <p class="ots-status">Looking for your ESPN leagues…</p>;
  if (leagues.kind !== "ok") {
    return <Body loaded={leagues} now={now()} onKey={props.onKey} onRetry={retry} />;
  }
  if (league === null) return <NoEspnLeague onRetry={retry} />;
  return (
    <>
      {known.length > 1 && (
        <label class="otl-pick">
          ESPN league
          <select
            value={league.leagueId}
            onChange={(event) => {
              const next = (event.target as HTMLSelectElement).value;
              storage.setItem(ESPN_CHOICE_KEY, next);
              setChosen(next);
            }}
          >
            {known.map((k) => (
              <option key={k.leagueId} value={k.leagueId}>
                League {k.leagueId} ({k.season})
              </option>
            ))}
          </select>
        </label>
      )}
      <p class="otl-note">
        ESPN data is as fresh as the last time this league was open on ESPN with the extension
        {ageText(league.readAt, now()) === "" ? "" : ` (${ageText(league.readAt, now())})`}.
      </p>
      <Body loaded={loaded} now={now()} onKey={props.onKey} onRetry={retry} />
    </>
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
  const newsLine = newsWindowText(advice.newsWindow, advice.refreshSeconds);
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
        {newsLine !== "" && <p class="otl-window">{newsLine}</p>}
        {advice.moves.length === 0 ? (
          <p>No add beats your roster by enough to be worth a claim this week.</p>
        ) : (
          <ol class="otl-moves">
            {advice.moves.map((move) => (
              <MoveItem key={move.add.playerId} move={move} now={props.now} />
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
            <TrendItem key={trend.player.playerId} trend={trend} now={props.now} />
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
  return trend.worthClaim ? points : `${points}: not worth a claim yet`;
}

function TrendItem(props: { readonly trend: WaiverTrend; readonly now: number }): JSX.Element {
  const { trend } = props;
  return (
    <li class="otl-move">
      <strong>
        <PlayerName player={trend.player} />
      </strong>
      <span class="otl-gain">{trend.adds.toLocaleString("en-US")} adds</span>
      <span class="otl-why">{trendWorth(trend)}</span>
      <NewsAge player={trend.player} now={props.now} />
    </li>
  );
}

function MoveItem(props: { readonly move: WaiverMove; readonly now: number }): JSX.Element {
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
      <NewsAge player={move.add} now={props.now} />
    </li>
  );
}

/** How old Sleeper's numbers on a suggested player are: news may have moved since. */
function NewsAge(props: { readonly player: WaiverPlayer; readonly now: number }) {
  const age = ageText(props.player.updatedAt, props.now);
  if (age === "") return null;
  return <span class="otl-news">Sleeper's projection for him: {age}</span>;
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
