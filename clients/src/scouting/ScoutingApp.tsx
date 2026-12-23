/**
 * The pre-draft scouting report: paste a Sleeper league (or pick an ESPN league the
 * extension sent from its league page), see each leaguemate's draft habits from the
 * league's past drafts (only the ones that repeat year to year) and, for Sleeper, who
 * the model expects them to take in rounds 1-2. Read-only.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { EarlyPick, LeaguemateReport, LikelyPick, ScoutingReport } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import {
  ageText,
  ESPN_CHOICE_KEY,
  leagueIdFromInput,
  loadChoice,
  loadEspnLeagues,
  loadPlatform,
  savePlatform,
  type LeagueFetch,
  type LoadedLeagues,
  type Platform,
} from "../league/load";
import { loadScouting, shareText, type Scouted } from "./load";
import { PageHeader } from "../site/PageHeader";
import { SiteFooter } from "../ui/SiteNav";

export interface ScoutingAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  /** Milliseconds since 1970 (tests pass a fixed clock). */
  readonly now?: () => number;
}

const CHOICE_KEY = "ontheclock.scouting.v1";

/** The league last scouted, else the one picked on the waiver page. */
export function rememberedLeague(storage: TextStore): string | null {
  const kept = storage.getItem(CHOICE_KEY);
  if (kept !== null && leagueIdFromInput(kept) !== null) return kept;
  return loadChoice(storage)?.leagueId ?? null;
}

export function ScoutingApp(props: ScoutingAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [platform, setPlatform] = useState<Platform>(() => loadPlatform(storage));
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  const pick = (next: Platform): void => {
    savePlatform(storage, next);
    setPlatform(next);
  };
  return (
    <div class="ots-frame">
      <PageHeader page={"scouting"} title="scouting" />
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
      {platform === "sleeper" ? (
        <SleeperScouting {...props} token={token} onKey={useKey} />
      ) : (
        <EspnScouting {...props} token={token} onKey={useKey} />
      )}
      <SiteFooter />
    </div>
  );
}

interface PartProps extends ScoutingAppProps {
  readonly token: string;
  readonly onKey: (key: string) => void;
}

/** One league's report, read again when the league or key changes. */
function useScouting(
  props: PartProps,
  platform: Platform,
  leagueId: string | null,
  attempt: number,
): Scouted | null {
  const { fetch, serverUrl, token } = props;
  const [scouted, setScouted] = useState<Scouted | null>(null);
  useEffect(() => {
    if (leagueId === null) return undefined;
    let live = true;
    setScouted(null);
    void loadScouting(fetch, serverUrl, token, leagueId, undefined, platform).then((result) => {
      if (live) setScouted(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  return scouted;
}

function SleeperScouting(props: PartProps): JSX.Element {
  const { storage } = props;
  const [leagueId, setLeagueId] = useState<string | null>(() => rememberedLeague(storage));
  const [attempt, setAttempt] = useState(0);
  const scouted = useScouting(props, "sleeper", leagueId, attempt);
  const choose = (id: string): void => {
    storage.setItem(CHOICE_KEY, id);
    setLeagueId(id);
    setAttempt((n) => n + 1);
  };
  return (
    <>
      <LeagueForm leagueId={leagueId} onChoose={choose} />
      {leagueId !== null && (
        <Body
          scouted={scouted}
          waiting="Reading the league's past drafts… the first look can take half a minute."
          onKey={props.onKey}
          onRetry={() => setAttempt((n) => n + 1)}
          now={props.now}
        />
      )}
    </>
  );
}

/** An ESPN league the extension sent from its league page (ESPN answers only with the
 * person's own login, so the server can't read it). */
function EspnScouting(props: PartProps): JSX.Element {
  const { fetch, serverUrl, token, storage } = props;
  const [leagues, setLeagues] = useState<LoadedLeagues | null>(null);
  const [chosen, setChosen] = useState<string | null>(() => storage.getItem(ESPN_CHOICE_KEY));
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
  const scouted = useScouting(props, "espn", league?.leagueId ?? null, attempt);
  const retry = (): void => setAttempt((n) => n + 1);
  if (leagues === null) {
    return (
      <p class="ots-status" role="status">
        Looking for your ESPN leagues…
      </p>
    );
  }
  if (leagues.kind !== "ok") {
    const failed: Scouted =
      leagues.kind === "needs-key"
        ? { kind: "needs-key", wrongKey: leagues.wrongKey }
        : { kind: "problem", message: leagues.message };
    return <Body scouted={failed} waiting="" onKey={props.onKey} onRetry={retry} />;
  }
  if (league === null) {
    return (
      <section class="ots-card osc-summary">
        <p>
          No ESPN league yet. Open your league's page on ESPN with the extension: it sends the
          league's past drafts here (read with your own ESPN login), then look again.
        </p>
        <button type="button" class="otl-refresh" onClick={retry}>
          Look again
        </button>
      </section>
    );
  }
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
      <Body
        scouted={scouted}
        waiting="Loading the report…"
        onKey={props.onKey}
        onRetry={retry}
        now={props.now}
      />
    </>
  );
}

function LeagueForm(props: {
  readonly leagueId: string | null;
  readonly onChoose: (leagueId: string) => void;
}): JSX.Element {
  const [value, setValue] = useState(props.leagueId ?? "");
  const [problem, setProblem] = useState("");
  return (
    <form
      class="otl-form osc-form"
      onSubmit={(event) => {
        event.preventDefault();
        const id = leagueIdFromInput(value);
        if (id === null) {
          setProblem("Paste a Sleeper league link or its number.");
          return;
        }
        setProblem("");
        props.onChoose(id);
      }}
    >
      <label>
        Sleeper league link or ID
        <input
          inputMode="url"
          autocomplete="off"
          maxLength={200}
          value={value}
          onInput={(event) => setValue((event.target as HTMLInputElement).value)}
        />
      </label>
      <button type="submit">Scout the league</button>
      {problem !== "" && (
        <p class="otd-problem" role="alert">
          {problem}
        </p>
      )}
    </form>
  );
}

function Body(props: {
  readonly scouted: Scouted | null;
  readonly waiting: string;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
  readonly now?: (() => number) | undefined;
}): JSX.Element {
  const { scouted } = props;
  if (scouted === null) {
    return (
      <p class="ots-status" role="status">
        {props.waiting}
      </p>
    );
  }
  if (scouted.kind === "needs-key") {
    return <KeyForm wrongKey={scouted.wrongKey} onKey={props.onKey} />;
  }
  if (scouted.kind === "problem") {
    return (
      <div class="ots-status">
        <p class="otd-problem" role="alert">
          {scouted.message}
        </p>
        <button type="button" class="otl-refresh" onClick={props.onRetry}>
          Try again
        </button>
      </div>
    );
  }
  return <Report report={scouted.report} now={(props.now ?? Date.now)()} />;
}

/** "Read from ESPN 3 h ago" for a report the extension sent; "" for Sleeper. */
export function freshnessText(report: ScoutingReport, now: number): string {
  const age = ageText(report.readAt, now);
  if (age === "") return "";
  return `Sent by the extension from the ESPN league page (${age}). Open the league on ESPN again to refresh it.`;
}

export function seasonsText(report: ScoutingReport): string {
  const seasons = report.seasonsRead;
  if (seasons.length === 0) return "No past drafts of this league were found.";
  const noun = seasons.length === 1 ? "season" : "seasons";
  return `Read ${seasons.length} past ${noun} of this league (${seasons.join(", ")}).`;
}

export function Report(props: {
  readonly report: ScoutingReport;
  readonly now?: number;
}): JSX.Element {
  const { report } = props;
  const fresh = freshnessText(report, props.now ?? Date.now());
  return (
    <>
      <section class="ots-card osc-summary" aria-labelledby="osc-summary-title">
        <h2 id="osc-summary-title" class="osc-kicker">
          Before the draft
        </h2>
        <p class="osc-headline">{seasonsText(report)}</p>
        {fresh !== "" && <p class="otl-note">{fresh}</p>}
        <details class="osc-fold">
          <summary>How this is figured</summary>
          <p class="otl-note">{report.method}</p>
          {report.notes.length > 0 && (
            <ul class="osc-notes">
              {report.notes.map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          )}
        </details>
      </section>
      <ul class="osc-grid" aria-label="Leaguemates">
        {report.leaguemates.map((mate) => (
          <li key={mate.managerId}>
            <Mate mate={mate} rounds={report.earlyRounds} teams={report.teams} />
          </li>
        ))}
      </ul>
    </>
  );
}

/** How many of three dots a confidence fills. */
const DOTS: Readonly<Record<string, number>> = { none: 0, low: 1, medium: 2, high: 3 };

function Mate(props: {
  readonly mate: LeaguemateReport;
  readonly rounds: number;
  readonly teams: number;
}): JSX.Element {
  const { mate } = props;
  const title = `osc-mate-${mate.managerId}`;
  return (
    <article class="ots-card osc-mate" aria-labelledby={title}>
      <header class="osc-mate-head">
        {mate.teamSlot !== null && <span class="osc-slot">Pick {mate.teamSlot}</span>}
        <h2 id={title}>{mate.teamName}</h2>
      </header>
      <p class={`osc-confidence osc-${mate.confidence}`}>
        <span class={`osc-dots osc-dots-${DOTS[mate.confidence] ?? 0}`} aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
        {mate.confidenceText}
      </p>
      {mate.habits.length > 0 && (
        <ul class="osc-habits" aria-label={`${mate.teamName}: habits that repeat`}>
          {mate.habits.map((habit) => (
            <li key={habit.key}>{habit.text}</li>
          ))}
        </ul>
      )}
      {mate.seasons > 0 && mate.habits.length === 0 && (
        <p class="osc-quiet">Nothing stands out from the league in their past drafts.</p>
      )}
      {mate.noPattern.length > 0 && (
        <details class="osc-quiet osc-nopattern">
          <summary>
            <span class="osc-tag">No pattern</span> {mate.noPattern.length} habit
            {mate.noPattern.length === 1 ? "" : "s"} don't repeat
          </summary>
          {mate.noPattern.join(", ")}: these don't repeat from one season to the next, so they
          aren't shown.
        </details>
      )}
      {mate.earlyPicks.length > 0 && (
        <EarlyTable mate={mate} rounds={props.rounds} teams={props.teams} />
      )}
    </article>
  );
}

/** "1.03": round 1, its third pick. */
export function pickLabel(pick: EarlyPick, teams: number): string {
  if (teams <= 0) return `Pick ${pick.pickNo}`;
  const inRound = pick.pickNo - (pick.round - 1) * teams;
  return `${pick.round}.${String(inRound).padStart(2, "0")}`;
}

export function likelyText(player: LikelyPick): string {
  const where = [player.position, player.nflTeam].filter((p) => p !== null).join(", ");
  const name = where === "" ? player.name : `${player.name} (${where})`;
  return `${name} ${shareText(player.probability)}`;
}

function EarlyTable(props: {
  readonly mate: LeaguemateReport;
  readonly rounds: number;
  readonly teams: number;
}): JSX.Element {
  const { mate, rounds, teams } = props;
  return (
    <table class="otl-table osc-early">
      <caption>Likely picks, rounds 1-{rounds}</caption>
      <thead>
        <tr>
          <th scope="col">Pick</th>
          <th scope="col">Likeliest players (share of simulated drafts)</th>
        </tr>
      </thead>
      <tbody>
        {mate.earlyPicks.map((pick) => (
          <tr key={pick.pickNo}>
            <th scope="row">{pickLabel(pick, teams)}</th>
            <td>
              {pick.likely.length === 0 ? (
                "—"
              ) : (
                <div class="osc-likely">
                  {pick.likely.map((player) => (
                    <div key={player.name} class="osc-lp" title={likelyText(player)}>
                      <span class="osc-lp-name">
                        {player.name}
                        <small>
                          {[player.position, player.nflTeam].filter((p) => p !== null).join(" · ")}
                        </small>
                      </span>
                      <span class="osc-lp-bar" aria-hidden="true">
                        <i style={{ width: `${Math.round(player.probability * 100)}%` }} />
                      </span>
                      <b>{shareText(player.probability)}</b>
                    </div>
                  ))}
                </div>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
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
      <p>Scouting reports are open to invited users. Enter your access key.</p>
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
          That key didn't work. Check you copied all of it (it starts with otc_), or ask the person
          who invited you for a new one.
        </p>
      )}
      <button type="submit">Show the report</button>
    </form>
  );
}
