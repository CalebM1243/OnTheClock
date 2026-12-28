/**
 * Each team's playoff (and title) chances after every week of the season: the story of
 * when a season was won or lost. Lines are told apart by more than colour: your team
 * is thick with round markers, a team you pick is thick with square markers, every
 * team is labelled at the end of its line, and a table gives the same numbers.
 */
import { Problem } from "../site/Problem";
import { TeamTap } from "./TeamTap";
import { BeforeWeekOne } from "./BeforeWeekOne";
import { Bracket } from "./Bracket";
import { chatLeague, ChatCopy } from "./ChatCopy";
import { oddsText } from "./chat-text";
import { GamesLeft } from "./GamesLeft";
import { PickWinners, type PickSource } from "./PickWinners";
import { Stale } from "./Stale";
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { PlayoffOdds as Odds, OddsSwingOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { LeagueFetch, Platform } from "./load";
import { TeamDisc, teamLetters } from "../site/TeamDisc";
import { ChartBox, mainLines, namedLines } from "./chartkit";
import { More } from "./More";
import { teamLabel, teamLabelFor } from "./names";
import { Figure, TeamRow } from "./TeamRow";
import { loadPlayoffOdds, type LoadedOdds } from "./oddsLoad";
import {
  CHART,
  chanceWords,
  chartSummary,
  curveOf,
  labelRows,
  ownChance,
  pathOf,
  percent,
  roundText,
  subjectOf,
  swingText,
  xAt,
  yAt,
  type ChanceParts,
  type Metric,
  type OwnChance as Own,
} from "./oddsChart";
import { Loading } from "./Loading";
import { ScrubBox, ScrubMarks } from "./odds-scrub";
import { ShareChance } from "../share/ShareButton";
import { NeedsKey } from "./NeedsKey";
import { useMoreLines } from "./more-facts";
import { oddsLine } from "./more-lines";

export interface PlayoffOddsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string;
  /** Remembers the team picked on the chart, per league (ESPN doesn't say which is yours; with a waivers read of the league the server marks it). */
  readonly storage: TextStore;
}

const PICKED_KEY = "ontheclock.league.odds-team.v1";

/** The team this browser last picked on the chart of `leagueId`, or `null`. */
export function loadPicked(storage: TextStore, leagueId: string): number | null {
  try {
    const saved: unknown = JSON.parse(storage.getItem(PICKED_KEY) ?? "{}");
    const team = (saved as Record<string, unknown>)[leagueId];
    return typeof team === "number" && Number.isInteger(team) ? team : null;
  } catch {
    return null;
  }
}

export function savePicked(storage: TextStore, leagueId: string, team: number | null): void {
  let saved: Record<string, unknown> = {};
  try {
    const parsed: unknown = JSON.parse(storage.getItem(PICKED_KEY) ?? "{}");
    if (typeof parsed === "object" && parsed !== null) saved = parsed as Record<string, unknown>;
  } catch {
    saved = {};
  }
  const kept = Object.fromEntries(Object.entries(saved).filter(([id]) => id !== leagueId));
  storage.setItem(PICKED_KEY, JSON.stringify(team === null ? kept : { ...kept, [leagueId]: team }));
}

export function PlayoffOdds(props: PlayoffOddsProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, username, storage } = props;
  const [loaded, setLoaded] = useState<LoadedOdds | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadPlayoffOdds(fetch, serverUrl, token, { platform, leagueId, username }).then(
      (result) => {
        if (live) setLoaded(result);
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, attempt]);
  useMoreLines(leagueId, loaded?.kind === "ok" ? { odds: oddsLine(loaded.odds) } : undefined);
  if (loaded === null) return <Loading>Playing out your league's season…</Loading>;
  if (loaded.kind === "needs-key") {
    return <NeedsKey wrongKey={loaded.wrongKey} />;
  }
  if (loaded.kind === "stale") {
    return loaded.waiting === true ? (
      <BeforeWeekOne page="odds" message={loaded.message} />
    ) : (
      <Stale message={loaded.message} />
    );
  }
  if (loaded.kind !== "ok") {
    return (
      <Problem
        page
        what="the playoff odds"
        message={loaded.message}
        onRetry={() => setAttempt((n) => n + 1)}
      />
    );
  }
  const source = { serverUrl, fetch, token, platform, leagueId, username };
  return <OddsView odds={loaded.odds} storage={storage} source={source} />;
}

function OddsView(props: {
  readonly odds: Odds;
  readonly storage: TextStore;
  readonly source: PickSource;
}): JSX.Element {
  const { odds, storage, source } = props;
  const { leagueId } = source;
  const [metric, setMetric] = useState<Metric>("playoffs");
  const [picked, setPickedState] = useState<number | null>(() => loadPicked(storage, leagueId));
  const setPicked = (team: number | null): void => {
    savePicked(storage, leagueId, team);
    setPickedState(team);
  };
  const label = metric === "title" ? "Title chances" : "Playoff chances";
  const own = ownChance(odds, metric, picked);
  const drawn = (odds.bracket?.rounds ?? []).length > 0;
  return (
    <div class="otl-page" data-cols="">
      <section class="ots-card otl-leadcard otl-wide" aria-labelledby="otl-odds-title">
        <h2 id="otl-odds-title" data-page-heading>
          {odds.bracket ? "Your title chance" : `${label}, week by week`}
        </h2>
        <OwnChance odds={odds} own={own} bar={own === null ? null : chanceOf(odds, metric, own)} />
        <Bracket odds={odds} />
        {drawn && <h3 class="otl-bk-title">Chances at the title</h3>}
        <BracketList odds={odds} picked={picked} />
        <ShareChance odds={odds} team={subjectOf(odds, picked)} />
        <ChatCopy
          tab="odds"
          league={chatLeague(storage, source.platform, leagueId)}
          text={(head) => oddsText(head, odds)}
        />
      </section>
      <div class="otl-col">
        <GamesLeft odds={odds} team={chosenTeam(odds, picked)} />
        <PickWinners
          odds={odds}
          team={chosenTeam(odds, picked)}
          source={source}
          storage={storage}
        />
        <section class="ots-card" aria-labelledby="otl-oddsline-title">
          <div class="otl-headline">
            <h2 id="otl-oddsline-title">
              {odds.bracket ? "Before the playoffs started, week by week" : "After each week"}
            </h2>
            <MetricSwitch metric={metric} onPick={setMetric} />
          </div>
          <Chart odds={odds} metric={metric} picked={picked} />
          <Swings odds={odds} />
          <OddsTable odds={odds} metric={metric} />
          <More label="How the odds work">
            <p class="otl-note">
              Each point is what the odds were after that week, using only the games played by then
              and the schedule ahead. {odds.playoffTeams} of {odds.teams.length} teams make the
              playoffs
              {odds.inSeason ? "; the season is still going" : ""}.
            </p>
          </More>
        </section>
      </div>
      <TeamPicker odds={odds} metric={metric} picked={picked} onPick={setPicked} />
    </div>
  );
}

function MetricSwitch(props: {
  readonly metric: Metric;
  readonly onPick: (metric: Metric) => void;
}): JSX.Element {
  return (
    <div class="otl-platforms" role="group" aria-label="Chances to show">
      {(["playoffs", "title"] as const).map((name) => (
        <button
          key={name}
          type="button"
          aria-pressed={props.metric === name}
          onClick={() => props.onPick(name)}
        >
          {name === "playoffs" ? "Playoffs" : "Title"}
        </button>
      ))}
    </div>
  );
}

/** Whose games are listed: the team tapped in the list below, else your own. */
function chosenTeam(odds: Odds, picked: number | null): number | null {
  return odds.teams.some((t) => t.team === picked) ? picked : subjectOf(odds, null);
}

/** The chance behind the big text, from 0 to 1, for its bar; null when there is none to
 * draw (a team that is out, or the title already won). */
function chanceOf(odds: Odds, metric: Metric, own: Own): number | null {
  if (odds.bracket) {
    const row = odds.bracket.teams.find((t) => t.team === own.team);
    return row?.state === "in" ? row.title : null;
  }
  const team = odds.teams.find((t) => t.team === own.team);
  return team === undefined ? null : (curveOf(team, metric).at(-1) ?? null);
}

/** The chance this page is about, first: yours (or the picked team's), in words. */
function OwnChance(props: {
  readonly odds: Odds;
  readonly own: Own | null;
  readonly bar: number | null;
}): JSX.Element {
  const { own, bar, odds } = props;
  if (own === null) {
    return <p class="otl-now-none">Pick your team below to see its chance.</p>;
  }
  return (
    <div class="otl-now" role="group" aria-label={own.spoken}>
      <div class="otl-now-about" aria-hidden="true">
        <TeamDisc
          team={own.team}
          name={teamLabel(odds.teamNames, own.team)}
          mine={own.isMine}
          size="s"
        />
        <span>
          {own.isMine && own.about.startsWith("to ") ? "Your chance " : ""}
          {own.about}
        </span>
      </div>
      <div class="otl-now-num" aria-hidden="true">
        {own.big.replace("under ", "<").replace("over ", ">")}
      </div>
      <div class="otl-now-text" aria-hidden="true">
        {own.parts === undefined ? own.detail : <Parts parts={own.parts} />}
      </div>
      {bar !== null && (
        <span class="otl-chance otl-now-bar" aria-hidden="true">
          <span class="otl-chance-now" style={{ width: `${(bar * 100).toFixed(1)}%` }} />
        </span>
      )}
    </div>
  );
}

/** How the chance moved since last week, then the small facts, each led by its figure. */
function Parts(props: { readonly parts: ChanceParts }): JSX.Element {
  const { move, facts } = props.parts;
  return (
    <>
      {move !== null && (
        <span class="otl-now-move" data-way={move.way}>
          {move.way !== "same" && (move.way === "up" ? "\u25b2 " : "\u25bc ")}
          {move.text}
        </span>
      )}
      {facts.map((fact) => (
        <span key={fact.word} class="otl-now-fact">
          <strong class="otl-fig-num">{fact.figure}</strong> {fact.word}
        </span>
      ))}
    </>
  );
}

const CAVEATS: Readonly<Record<string, string>> = {
  "rebuilt from the seeds":
    "The league's own bracket wasn't read, so this one is rebuilt from the seeds and the weeks played.",
  "ESPN brackets are untested":
    "ESPN playoff brackets have not been tested on a real league yet: check the pairings.",
};

/** Who is still in once the playoffs have started, best chance first, and who is out. */
function BracketList(props: {
  readonly odds: Odds;
  readonly picked: number | null;
}): JSX.Element | null {
  const { odds, picked } = props;
  const bracket = odds.bracket;
  if (!bracket) return null;
  const name = (team: number): string => teamLabelFor(odds.teamNames, team, odds.mine);
  const stillIn = bracket.teams.filter((t) => t.state !== "out");
  const out = bracket.teams.filter((t) => t.state === "out" && t.outRound !== null);
  return (
    <div class="otl-bk">
      {stillIn.length > 0 && (
        <ul
          class="otl-teams otl-bk-list"
          aria-label="Teams still in the playoffs, best chance first"
        >
          {stillIn.map((t) => (
            <li
              key={t.team}
              class={
                t.team === odds.mine || t.team === picked
                  ? "otl-bk-row otl-bk-mine ot-taps"
                  : "otl-bk-row ot-taps"
              }
            >
              <TeamRow
                opens
                team={t.team}
                name={name(t.team)}
                mine={t.team === odds.mine}
                right={
                  <Figure>
                    {t.state === "champion" ? "Champion" : chanceWords(t.title, false)}
                  </Figure>
                }
              >
                {t.state === "in" && (
                  <span class="otl-team-sub">
                    {t.opponent === null ? "bye" : `vs ${name(t.opponent)}`}
                  </span>
                )}
              </TeamRow>
            </li>
          ))}
        </ul>
      )}
      {out.length > 0 && (
        <ul class="otl-bk-out" aria-label="Teams out of the playoffs">
          {out.map((t) => (
            <li key={t.team}>
              {name(t.team)}: out in {roundText(t.outRound ?? "")}
            </li>
          ))}
        </ul>
      )}
      {bracket.round !== "done" && (
        <p class="otl-note">Good to a few points. Lineups can still change.</p>
      )}
      {bracket.note !== null && <p class="otl-note">{bracket.note}</p>}
      {bracket.caveats.map((c) => (
        <p key={c} class="otl-note">
          {CAVEATS[c] ?? c}
        </p>
      ))}
    </div>
  );
}

/** Gives the names the room left over, so the oldest week in view isn't half behind them. */
function wholeColumns(box: HTMLElement): void {
  const [name, ...weeks] = box.querySelectorAll<HTMLElement>("thead th");
  if (!name) return;
  name.style.minWidth = "";
  if (box.scrollWidth <= box.clientWidth) return;
  const room = box.clientWidth - name.getBoundingClientRect().width;
  // The weeks that fit whole, counted from the newest: their widths differ (">99%").
  let used = 0;
  for (const week of weeks.reverse()) {
    const width = week.getBoundingClientRect().width;
    if (used + width > room) break;
    used += width;
  }
  if (used > 0) name.style.minWidth = `${box.clientWidth - used}px`;
}

/** A box that scrolls sideways and opens on the newest week (the right-hand end), where a
 * narrow screen would otherwise show the oldest weeks and cut the rest off. */
function Scroller(props: { readonly children: ComponentChildren }): JSX.Element {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = box.current;
    if (el === null) return;
    const toEnd = (): void => {
      wholeColumns(el);
      el.scrollLeft = el.scrollWidth;
    };
    toEnd();
    // The table sits in a closed <details>, which has no width until it opens.
    const details = el.closest("details");
    details?.addEventListener("toggle", toEnd);
    return () => details?.removeEventListener("toggle", toEnd);
  }, []);
  return (
    <div
      ref={box}
      class="otl-scroll"
      tabindex={0}
      role="region"
      aria-label="Chart, scrolls sideways"
    >
      {props.children}
    </div>
  );
}

const TICKS = [0, 0.25, 0.5, 0.75, 1] as const;

type Kind = "mine" | "picked" | "lead" | "other";

/** Drawn at the width the screen gives it: the whole season fits a phone, which names only
 * the lines that matter most and leaves the rest faint. */
function Chart(props: {
  readonly odds: Odds;
  readonly metric: Metric;
  readonly picked: number | null;
}): JSX.Element {
  const { odds, metric, picked } = props;
  const now = (team: Odds["teams"][number]): number => curveOf(team, metric).at(-1) ?? 0;
  const ranked = [...odds.teams].sort((a, b) => now(b) - now(a)).map((t) => t.team);
  const first = [odds.mine, picked].filter((team) => team !== null);
  const main = mainLines(ranked, odds.mine, picked);
  const kindOf = (team: number): Kind =>
    team === odds.mine ? "mine" : team === picked ? "picked" : main.has(team) ? "lead" : "other";
  // The later a line is drawn, the more of it shows: yours and the picked one come last.
  const layers: readonly Kind[] = ["other", "lead", "picked", "mine"];
  const order = [...odds.teams].sort(
    (a, b) => layers.indexOf(kindOf(a.team)) - layers.indexOf(kindOf(b.team)),
  );
  return (
    <ScrubBox odds={odds} metric={metric} picked={picked}>
      {(at) => (
        <ChartBox height={CHART.height} label={chartSummary(odds, metric)}>
          {(width) => {
            const named = namedLines(ranked, width, odds.mine, picked);
            const few = named.size < ranked.length;
            const labels = labelRows(
              odds.teams.filter((t) => named.has(t.team)),
              metric,
              undefined,
              first,
            );
            return (
              <g class={few ? "otl-few" : undefined}>
                <Grid weeks={odds.weeks} width={width} />
                {order.map((team) => (
                  <TeamLine
                    key={team.team}
                    odds={odds}
                    curve={curveOf(team, metric)}
                    team={team.team}
                    kind={kindOf(team.team)}
                    rings={metric === "playoffs"}
                    width={width}
                    labelY={labels.get(team.team)}
                  />
                ))}
                <ScrubMarks odds={odds} metric={metric} picked={picked} at={at} width={width} />
              </g>
            );
          }}
        </ChartBox>
      )}
    </ScrubBox>
  );
}

/** Lines across at each quarter, and the weeks under them: as many as have room. */
function Grid(props: { readonly weeks: readonly number[]; readonly width: number }): JSX.Element {
  const { weeks, width } = props;
  const step = Math.max(1, Math.ceil(weeks.length / Math.max(2, Math.floor(width / 40))));
  return (
    <>
      {TICKS.map((tick) => (
        <g key={tick}>
          <line
            class="otl-grid"
            x1={CHART.left}
            x2={width - CHART.right}
            y1={yAt(tick)}
            y2={yAt(tick)}
          />
          <text class="otl-axis" x={CHART.left - 6} y={yAt(tick) + 4} text-anchor="end">
            {Math.round(tick * 100)}%
          </text>
        </g>
      ))}
      {weeks.map((week, i) =>
        (weeks.length - 1 - i) % step === 0 ? (
          <text
            key={week}
            class="otl-axis"
            x={xAt(i, weeks.length, width)}
            y={CHART.height - 10}
            text-anchor="middle"
          >
            {week}
          </text>
        ) : null,
      )}
    </>
  );
}

function TeamLine(props: {
  readonly odds: Odds;
  readonly curve: readonly number[];
  readonly team: number;
  readonly kind: Kind;
  readonly rings: boolean;
  readonly width: number;
  /** Where its letters stand; undefined when there is no room for them. */
  readonly labelY: number | undefined;
}): JSX.Element {
  const { odds, curve, team, kind, width } = props;
  const swung = new Set(odds.swings.filter((s) => s.team === team).map((s) => s.week));
  const x = (i: number): number => xAt(i, odds.weeks.length, width);
  return (
    <g class={`otl-line otl-${kind}`}>
      <title>{teamLabelFor(odds.teamNames, team, odds.mine)}</title>
      <path d={pathOf(curve, width)} fill="none" />
      {(kind === "mine" || kind === "picked") &&
        curve.map((v, i) => <Marker key={i} kind={kind} x={x(i)} y={yAt(v)} />)}
      {props.rings &&
        curve.map((v, i) =>
          swung.has(odds.weeks[i] ?? -1) ? (
            <circle key={`s${i}`} class="otl-swing" cx={x(i)} cy={yAt(v)} r={7} />
          ) : null,
        )}
      {props.labelY !== undefined && (
        <text class="otl-end" x={width - CHART.right + 10} y={props.labelY + 4}>
          {teamLetters(teamLabel(odds.teamNames, team))}
        </text>
      )}
    </g>
  );
}

function Marker(props: {
  readonly kind: "mine" | "picked";
  readonly x: number;
  readonly y: number;
}): JSX.Element {
  const { kind, x, y } = props;
  return kind === "mine" ? (
    <circle cx={x} cy={y} r={4} />
  ) : (
    <rect x={x - 3.5} y={y - 3.5} width={7} height={7} />
  );
}

/** Every team with its chance now, best first. Tapping one draws its line thick. */
function TeamPicker(props: {
  readonly odds: Odds;
  readonly metric: Metric;
  readonly picked: number | null;
  readonly onPick: (team: number | null) => void;
}): JSX.Element {
  const { odds, metric, picked, onPick } = props;
  const now = (team: Odds["teams"][number]): number => curveOf(team, metric).at(-1) ?? 0;
  const teams = [...odds.teams].sort((a, b) => now(b) - now(a));
  const settled = !odds.inSeason && metric === "playoffs";
  return (
    <section class="ots-card" aria-labelledby="otl-oddsteams-title">
      <h2 id="otl-oddsteams-title">Every team, after week {odds.weeks.at(-1)}</h2>
      <p class="otl-team-sub">Tap a team to see its line on the chart.</p>
      <div class="otl-legend" role="group" aria-label="Highlight a team">
        {teams.map((team) => {
          const name = teamLabelFor(odds.teamNames, team.team, odds.mine);
          const mine = team.team === odds.mine;
          return (
            <button
              key={team.team}
              type="button"
              aria-pressed={picked === team.team}
              onClick={() => onPick(picked === team.team ? null : team.team)}
            >
              <TeamRow
                team={team.team}
                name={name}
                mine={mine}
                size="s"
                right={<span class="otl-fig-num">{percent(now(team), settled)}</span>}
              >
                <span class="otl-meter" data-mine={mine ? "" : undefined}>
                  <span style={{ width: `${(now(team) * 100).toFixed(1)}%` }} />
                </span>
              </TeamRow>
            </button>
          );
        })}
      </div>
    </section>
  );
}

function Swings(props: { readonly odds: Odds }): JSX.Element | null {
  const { odds } = props;
  if (odds.swings.length === 0) return null;
  return (
    <>
      <h3 class="otl-group">Biggest changes (circled on the chart)</h3>
      <ul class="otl-swings">
        {odds.swings.map((swing: OddsSwingOut) => (
          <li key={`${swing.team}-${swing.week}`}>
            <TeamTap
              alone
              team={swing.team}
              name={teamLabel(odds.teamNames, swing.team)}
              mine={swing.team === odds.mine}
              size="s"
            />
            <span>{swingText(odds, swing)}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

function OddsTable(props: { readonly odds: Odds; readonly metric: Metric }): JSX.Element {
  const { odds, metric } = props;
  return (
    <details class="otl-details">
      <summary>Show as a table</summary>
      <Scroller>
        <table class="otl-table otl-odds-table">
          <caption class="otl-sr">
            {metric === "title" ? "Title" : "Playoff"} chances after each week
          </caption>
          <thead>
            <tr>
              <th scope="col">Team</th>
              {odds.weeks.map((week) => (
                <th key={week} scope="col">
                  Wk {week}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {odds.teams.map((team) => (
              <tr key={team.team}>
                <th scope="row">
                  <TeamTap
                    team={team.team}
                    name={teamLabel(odds.teamNames, team.team)}
                    mine={team.team === odds.mine}
                    size="s"
                    alone
                  />{" "}
                  {teamLabelFor(odds.teamNames, team.team, odds.mine)}
                </th>
                {curveOf(team, metric).map((v, i, all) => (
                  <td key={i} class="num">
                    {percent(v, !odds.inSeason && metric === "playoffs" && i === all.length - 1)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </Scroller>
    </details>
  );
}
