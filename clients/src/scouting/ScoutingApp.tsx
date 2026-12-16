/**
 * The pre-draft scouting report: paste a Sleeper league, see each leaguemate's draft
 * habits from the league's past drafts (only the ones that repeat year to year) and
 * who the model expects them to take in rounds 1-2. Read-only.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { EarlyPick, LeaguemateReport, LikelyPick, ScoutingReport } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { leagueIdFromInput, loadChoice, type LeagueFetch } from "../league/load";
import { Logo } from "../ui/Panel";
import { loadScouting, shareText, type Scouted } from "./load";

export interface ScoutingAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

const CHOICE_KEY = "ontheclock.scouting.v1";

/** The league last scouted, else the one picked on the waiver page. */
export function rememberedLeague(storage: TextStore): string | null {
  const kept = storage.getItem(CHOICE_KEY);
  if (kept !== null && leagueIdFromInput(kept) !== null) return kept;
  return loadChoice(storage)?.leagueId ?? null;
}

export function ScoutingApp(props: ScoutingAppProps): JSX.Element {
  const { storage, fetch, serverUrl } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [leagueId, setLeagueId] = useState<string | null>(() => rememberedLeague(storage));
  const [scouted, setScouted] = useState<Scouted | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (leagueId === null) return undefined;
    let live = true;
    setScouted(null);
    void loadScouting(fetch, serverUrl, token, leagueId).then((result) => {
      if (live) setScouted(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, leagueId, attempt]);

  const choose = (id: string): void => {
    storage.setItem(CHOICE_KEY, id);
    setLeagueId(id);
    setAttempt((n) => n + 1);
  };
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  return (
    <div class="ots-frame">
      <header class="ots-header">
        <h1>
          <Logo size={26} /> OnTheClock <span>scouting report</span>
        </h1>
        <nav class="osc-links" aria-label="Other pages">
          <a href="../league/">League page</a>
          <a href="../">Draft panel</a>
        </nav>
      </header>
      <LeagueForm leagueId={leagueId} onChoose={choose} />
      {leagueId !== null && (
        <Body scouted={scouted} onKey={useKey} onRetry={() => setAttempt((n) => n + 1)} />
      )}
    </div>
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
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
}): JSX.Element {
  const { scouted } = props;
  if (scouted === null) {
    return (
      <p class="ots-status" role="status">
        Reading the league's past drafts… the first look can take half a minute.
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
  return <Report report={scouted.report} />;
}

export function seasonsText(report: ScoutingReport): string {
  const seasons = report.seasonsRead;
  if (seasons.length === 0) return "No past drafts of this league were found.";
  const noun = seasons.length === 1 ? "season" : "seasons";
  return `Read ${seasons.length} past ${noun} of this league (${seasons.join(", ")}).`;
}

export function Report(props: { readonly report: ScoutingReport }): JSX.Element {
  const { report } = props;
  return (
    <>
      <section class="ots-card osc-summary" aria-labelledby="osc-summary-title">
        <h2 id="osc-summary-title">Before the draft</h2>
        <p>{seasonsText(report)}</p>
        <p class="otl-note">{report.method}</p>
        {report.notes.length > 0 && (
          <ul class="osc-notes">
            {report.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        )}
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
        <h2 id={title}>{mate.teamName}</h2>
        {mate.teamSlot !== null && <span class="osc-slot">Pick {mate.teamSlot}</span>}
      </header>
      <p class={`osc-confidence osc-${mate.confidence}`}>{mate.confidenceText}</p>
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
        <p class="osc-quiet">
          <span class="osc-tag">No pattern</span> {mate.noPattern.join(", ")}: these don't repeat
          from one season to the next, so they aren't shown.
        </p>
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
            <td>{pick.likely.length === 0 ? "—" : pick.likely.map(likelyText).join(" · ")}</td>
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
          That key didn't work.
        </p>
      )}
      <button type="submit">Show the report</button>
    </form>
  );
}
