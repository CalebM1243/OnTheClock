/**
 * The weekly start/sit page: the best lineup the roster can field this week from the
 * waiver helper's projections, what to change in the lineup set now, and which calls
 * are too close to trust. Read-only: it never sets a lineup. See docs/WAIVERS.md.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { WaiverAdvice, WaiverPlayer, WaiverStartSit } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import {
  ESPN_CHOICE_KEY,
  ageText,
  loadAdvice,
  loadChoice,
  loadEspnAdvice,
  loadEspnLeagues,
  type LeagueFetch,
  type Loaded,
  type Platform,
} from "./load";

export interface StartSitPanelProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly now: () => number;
  readonly token: string;
  readonly platform: Platform;
}

/** The league chosen on the Waivers tab (Sleeper) or the ESPN league the extension last
 * sent, and its advice. */
export function StartSitPanel(props: StartSitPanelProps): JSX.Element {
  const { serverUrl, storage, fetch, token, platform } = props;
  const [attempt, setAttempt] = useState({ n: 0, refresh: false });
  const [loaded, setLoaded] = useState<Loaded | "no-league" | null>(null);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    const done = (result: Loaded | "no-league"): void => {
      if (live) setLoaded(result);
    };
    if (platform === "sleeper") {
      const choice = loadChoice(storage);
      if (choice === null) done("no-league");
      else {
        void loadAdvice(
          fetch,
          serverUrl,
          token,
          choice.leagueId,
          choice.username,
          undefined,
          attempt.refresh,
        ).then(done);
      }
    } else {
      void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
        if (result.kind !== "ok") {
          done(result);
          return;
        }
        const kept = storage.getItem(ESPN_CHOICE_KEY);
        const league = result.leagues.find((k) => k.leagueId === kept) ?? result.leagues[0];
        if (league === undefined) {
          done("no-league");
          return;
        }
        void loadEspnAdvice(fetch, serverUrl, token, league.leagueId).then(done);
      });
    }
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, storage, attempt]);
  const retry = (): void => setAttempt((a) => ({ n: a.n + 1, refresh: true }));

  if (loaded === null) return <p class="ots-status">Reading your league…</p>;
  if (loaded === "no-league") {
    return (
      <p class="ots-status">
        {platform === "sleeper"
          ? "Pick your Sleeper league on the Waivers tab first."
          : "No ESPN league yet: open your league on ESPN with the extension."}
      </p>
    );
  }
  if (loaded.kind === "needs-key") {
    return <p class="ots-status">Enter your access key on the Waivers tab first.</p>;
  }
  if (loaded.kind === "problem") {
    return (
      <div class="ots-status">
        <p class="otd-problem" role="alert">
          {loaded.message}
        </p>
        <button type="button" onClick={retry}>
          Try again
        </button>
      </div>
    );
  }
  return <StartSitView advice={loaded.advice} now={props.now()} onRefresh={retry} />;
}

export function StartSitView(props: {
  readonly advice: WaiverAdvice;
  readonly now: number;
  readonly onRefresh: () => void;
}): JSX.Element {
  const { advice } = props;
  const plan = advice.startSit ?? null;
  const age = ageText(advice.projectionsAt, props.now);
  if (plan === null) {
    return (
      <section class="ots-card" aria-labelledby="otl-ss-title">
        <h2 id="otl-ss-title">Week {advice.week} start/sit</h2>
        <p>The server didn't send lineup advice for this league yet. Try again in a moment.</p>
      </section>
    );
  }
  const byId = new Map(advice.roster.map((p) => [p.playerId, p]));
  return (
    <>
      <section class="ots-card" aria-labelledby="otl-ss-title">
        <h2 id="otl-ss-title">Week {advice.week} start/sit</h2>
        <p class="otl-age">
          {age === "" ? "Projection age unknown." : `Projections ${age}.`}{" "}
          <button type="button" class="otl-refresh" onClick={props.onRefresh}>
            Refresh
          </button>
        </p>
        <p class="otl-verdict" role="status">
          {verdict(plan, byId)}
        </p>
        {plan.start.length > 0 && <Changes plan={plan} byId={byId} />}
      </section>
      <CloseCalls plan={plan} byId={byId} />
      <LineupTable advice={advice} plan={plan} byId={byId} />
    </>
  );
}

function CloseCalls(props: {
  readonly plan: WaiverStartSit;
  readonly byId: ReadonlyMap<string, WaiverPlayer>;
}): JSX.Element | null {
  const { byId } = props;
  const closeCalls = props.plan.calls.filter((c) => c.close);
  if (closeCalls.length === 0) return null;
  return (
    <section class="ots-card" aria-labelledby="otl-ss-close">
      <h2 id="otl-ss-close">Close calls</h2>
      <ul class="otl-moves">
        {closeCalls.map((call) => (
          <li class="otl-move" key={call.playerId}>
            <span>{closeText(call, byId)}</span>
            <span class="otl-gain">{call.margin.toFixed(1)} pts</span>
          </li>
        ))}
      </ul>
      <p class="otl-note">
        One week's projection is off by several points either way, so a gap this small is close to a
        coin flip: use the latest news to break it.
      </p>
    </section>
  );
}

function LineupTable(props: {
  readonly advice: WaiverAdvice;
  readonly plan: WaiverStartSit;
  readonly byId: ReadonlyMap<string, WaiverPlayer>;
}): JSX.Element {
  const { plan, byId } = props;
  const starting = new Set(plan.starters);
  const bench = props.advice.roster.filter((p) => !starting.has(p.playerId));
  return (
    <section class="ots-card" aria-labelledby="otl-ss-lineup">
      <h2 id="otl-ss-lineup">Your best lineup</h2>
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
          {[...plan.starters, ...bench.map((p) => p.playerId)].map((id) => {
            const p = byId.get(id);
            if (p === undefined) return null;
            return (
              <tr key={id}>
                <td>
                  {label(p)}
                  {p.injury !== null && <span class="otl-hurt"> ({p.injury})</span>}
                </td>
                <td>{p.position ?? "?"}</td>
                <td class="num">{p.projected.toFixed(1)}</td>
                <td>{rowText(plan, id)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p class="otl-note">
        The lineup is the one with the most projected points for your league's seats (flex and
        superflex included), from the same projections as the waiver moves. On 2025 leagues,
        following only changes worth 8 or more points came out about even with managers' own lineups
        and smaller changes lost points, so treat it as a second opinion. This page never sets a
        lineup for you, and it can't tell which games are already over: check kickoff times before
        you change a lineup.
      </p>
    </section>
  );
}

function label(player: WaiverPlayer): string {
  const where = [player.position, player.team].filter((part) => part !== null).join(", ");
  return where === "" ? player.name : `${player.name} (${where})`;
}

/** The headline: whether the lineup set now needs changes, and what they add. */
export function verdict(plan: WaiverStartSit, byId: ReadonlyMap<string, WaiverPlayer>): string {
  const total = `${plan.total.toFixed(1)} projected points`;
  if (plan.setLineup === null) return `Your best lineup this week: ${total}.`;
  if (plan.start.length === 0) {
    return `Your lineup is already the best one: ${total}. No changes.`;
  }
  const n = plan.start.length;
  const names = (ids: readonly string[]): string =>
    ids.map((id) => byId.get(id)?.name ?? id).join(", ");
  const what =
    `Start ${names(plan.start)}; sit ` +
    `${plan.sit.length === 0 ? "nobody (an open seat)" : names(plan.sit)}.`;
  const gain = `${plan.gain.toFixed(1)} projected points`;
  if (!plan.confident) {
    return (
      `Your lineup is close to the best one: ${n === 1 ? "1 change" : `${n} changes`} would ` +
      `add only ${gain}, too little to trust (see below). ${what}`
    );
  }
  return (
    `${n === 1 ? "1 change" : `${n} changes`} adds ${gain} ` +
    `(${(plan.setTotal ?? 0).toFixed(1)} now, ${plan.total.toFixed(1)} after). ${what}`
  );
}

function Changes(props: {
  readonly plan: WaiverStartSit;
  readonly byId: ReadonlyMap<string, WaiverPlayer>;
}): JSX.Element {
  const { plan, byId } = props;
  return (
    <ul class="otl-moves">
      {plan.start.map((id) => (
        <li class="otl-move" key={`s${id}`}>
          <strong>Start {byId.get(id)?.name ?? id}</strong>
          <span class="otl-gain">{(byId.get(id)?.projected ?? 0).toFixed(1)} pts</span>
        </li>
      ))}
      {plan.sit.map((id) => (
        <li class="otl-move" key={`t${id}`}>
          <strong>Sit {byId.get(id)?.name ?? id}</strong>
          <span class="otl-gain">{(byId.get(id)?.projected ?? 0).toFixed(1)} pts</span>
        </li>
      ))}
    </ul>
  );
}

/** One close call, in words. */
export function closeText(
  call: WaiverStartSit["calls"][number],
  byId: ReadonlyMap<string, WaiverPlayer>,
): string {
  const name = byId.get(call.playerId)?.name ?? call.playerId;
  if (call.instead === null) return `${name} is your only option for that seat.`;
  return `${name} over ${byId.get(call.instead)?.name ?? call.instead}`;
}

function rowText(plan: WaiverStartSit, id: string): string {
  const advised = plan.starters.includes(id);
  if (plan.setLineup === null) return advised ? "Start" : "Bench";
  const set = plan.setLineup.includes(id);
  if (advised && set) return "Starting";
  if (advised) return "Move in";
  return set ? "Move out" : "Bench";
}
