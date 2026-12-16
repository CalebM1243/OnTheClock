/**
 * The league's draft against what the players really scored: each pick's value (the
 * starting-lineup points its drafter's class lost without him) against what that
 * draft slot returned across the league, and a hindsight grade per team.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type {
  SeasonDraftCurvePoint,
  SeasonDraftPick,
  SeasonDraftReport,
  SeasonDraftTeam,
} from "../core/api.gen";
import { loadDraftReport, type LoadedDraft } from "./draft-load";
import type { DraftPickResult } from "./recap";
import type { LeagueFetch, Platform } from "./load";

export interface DraftVsRealityProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly onKey: (key: string) => void;
}

type Names = Readonly<Partial<Record<string, string>>> | undefined;

export function teamName(names: Names, team: number): string {
  return names?.[String(team)] ?? `Team ${team}`;
}

export function signed(value: number): string {
  const text = value.toFixed(1);
  return value > 0 ? `+${text}` : text;
}

/** "Name (RB), pick 14" or, in an auction, "Name (RB), $42". */
export function pickText(pick: SeasonDraftPick, auction: boolean): string {
  const where = auction && pick.amount !== null ? `$${pick.amount}` : `pick ${pick.pickNo}`;
  return `${pick.name}${pick.position === null ? "" : ` (${pick.position})`}, ${where}`;
}

/** The picks as the season recap's draft awards take them (keepers left out). */
export function recapDraft(report: SeasonDraftReport): DraftPickResult[] {
  return report.picks
    .filter((p) => !p.keeper)
    .map((p) => ({
      team: teamName(report.teamNames, p.team),
      player: p.name,
      round: p.round,
      surplus: p.over,
    }));
}

/** The league's draft for the recap: `undefined` while loading or when there is none
 * (the recap then skips its draft awards). */
export function useRecapDraft(
  fetch: LeagueFetch,
  serverUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  wanted: boolean,
): DraftPickResult[] | undefined {
  const [draft, setDraft] = useState<DraftPickResult[] | undefined>(undefined);
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    setDraft(undefined);
    void loadDraftReport(fetch, serverUrl, token, platform, leagueId).then((result) => {
      if (live && result.kind === "ok") setDraft(recapDraft(result.report));
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, wanted]);
  return draft;
}

export function DraftVsReality(props: DraftVsRealityProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId } = props;
  const [loaded, setLoaded] = useState<LoadedDraft | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadDraftReport(fetch, serverUrl, token, platform, leagueId).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  if (loaded === null) return <p class="ots-status">Grading your league's draft…</p>;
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
  return <ReportView report={loaded.report} names={loaded.report.teamNames} />;
}

export function ReportView(props: { readonly report: SeasonDraftReport; readonly names: Names }) {
  const { report, names } = props;
  const auction = report.kind === "auction";
  return (
    <>
      <section class="ots-card" aria-labelledby="otv-teams-title">
        <h2 id="otv-teams-title">Draft grades in hindsight</h2>
        <TeamBars teams={report.teamDrafts} names={names} />
        <table class="otl-table">
          <thead>
            <tr>
              <th scope="col">Team</th>
              <th scope="col">Grade</th>
              <th scope="col">Over expected</th>
              <th scope="col">Best pick</th>
              <th scope="col">Worst pick</th>
            </tr>
          </thead>
          <tbody>
            {report.teamDrafts.map((team) => (
              <tr key={team.team}>
                <td>
                  {team.rank}. {teamName(names, team.team)}
                </td>
                <td>
                  <strong>{team.grade}</strong>
                </td>
                <td class="num">{signed(team.over)}</td>
                <td>{team.best === null ? "" : pickText(team.best, auction)}</td>
                <td>{team.worst === null ? "" : pickText(team.worst, auction)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p class="otl-note">
          Graded on {report.weeksGraded} played weeks. A pick's value is the starting-lineup points
          his team's draft class lost without him (open spots count as a waiver pickup), whatever
          happened to him after the draft. "Over expected" is that value minus what the same draft
          slot returned across this whole league; the grade compares teams with each other, so an
          average draft is a B. Keepers aren't counted. Hindsight, not a judgment of the pick when
          it was made.
        </p>
      </section>
      <section class="ots-card" aria-labelledby="otv-chart-title">
        <h2 id="otv-chart-title">Every pick against its slot</h2>
        <PickScatter report={report} />
      </section>
      <section class="ots-card" aria-labelledby="otv-steals-title">
        <h2 id="otv-steals-title">Biggest steals</h2>
        <PickList picks={report.steals} names={names} auction={auction} empty="No steals yet." />
      </section>
      <section class="ots-card" aria-labelledby="otv-busts-title">
        <h2 id="otv-busts-title">Biggest busts</h2>
        <PickList picks={report.busts} names={names} auction={auction} empty="No busts yet." />
      </section>
      <section class="ots-card" aria-labelledby="otv-rounds-title">
        <h2 id="otv-rounds-title">
          {auction ? "Best value by price tier" : "Best value by round"}
        </h2>
        <ol class="otl-moves">
          {report.roundBests.map((row) => (
            <li key={row.round} class="otl-move">
              <strong>
                {auction ? "Tier" : "Round"} {row.round}: {pickText(row.best, auction)}
              </strong>
              <span class="otl-gain">{signed(row.best.over)} pts</span>
              <span class="otl-why">
                Picked by {teamName(names, row.best.team)}: {row.best.value.toFixed(1)} points of
                lineup against {row.best.expected.toFixed(1)} expected
              </span>
            </li>
          ))}
        </ol>
      </section>
    </>
  );
}

function PickList(props: {
  readonly picks: readonly SeasonDraftPick[];
  readonly names: Names;
  readonly auction: boolean;
  readonly empty: string;
}): JSX.Element {
  if (props.picks.length === 0) return <p>{props.empty}</p>;
  return (
    <ol class="otl-moves">
      {props.picks.map((pick) => (
        <li key={pick.pickNo} class="otl-move">
          <strong>{pickText(pick, props.auction)}</strong>
          <span class="otl-gain">{signed(pick.over)} pts</span>
          <span class="otl-why">
            Picked by {teamName(props.names, pick.team)}: {pick.value.toFixed(1)} points of lineup
            against {pick.expected.toFixed(1)} expected
          </span>
        </li>
      ))}
    </ol>
  );
}

const WIDTH = 640;

/** Where the team bars go: team names in the first {@link NAME_ROOM} px, then room for a
 * value label on each side of the bars ({@link VALUE_ROOM}), so the longest bar's label
 * never runs into a name or off the chart. */
export const NAME_ROOM = 150;
export const VALUE_ROOM = 60;
const MID = NAME_ROOM + VALUE_ROOM + (WIDTH - NAME_ROOM - 2 * VALUE_ROOM) / 2;
const HALF = (WIDTH - NAME_ROOM - 2 * VALUE_ROOM) / 2;

export function barLayout(
  over: number,
  biggest: number,
): { x: number; width: number; labelX: number; anchor: "start" | "end" } {
  const length = (Math.abs(over) / Math.max(biggest, 1)) * HALF;
  const good = over >= 0;
  return {
    x: good ? MID : MID - length,
    width: Math.max(length, 1),
    labelX: good ? MID + length + 6 : MID - length - 6,
    anchor: good ? "start" : "end",
  };
}

/** Rough width of a character in ems for the page's sans-serif font, erring wide: a
 * name is cut by estimated width, not by count, so "WWWW..." fits as well as "iiii...". */
export function charEms(c: string): number {
  if ("WMmw@%".includes(c)) return 0.95;
  if ("ijlI.,:;'|! ".includes(c)) return 0.34;
  if ("frt()[]-".includes(c)) return 0.42;
  if (c >= "A" && c <= "Z") return 0.72;
  if (c >= "0" && c <= "9") return 0.6;
  return 0.58;
}

export function textEms(text: string): number {
  let sum = 0;
  for (const c of text) sum += charEms(c);
  return sum;
}

/** The name column's room for text in ems (13 px labels, 8 px gap). */
const NAME_EMS = (NAME_ROOM - 10) / 13;

/** A team name short enough for the name column (the full name stays in the tooltip
 * and the table). */
export function shortName(name: string): string {
  if (textEms(name) <= NAME_EMS) return name;
  let cut = "";
  for (const c of name) {
    if (textEms(cut + c) + charEms("…") > NAME_EMS) break;
    cut += c;
  }
  return `${cut.trimEnd()}…`;
}

/** Each team's total over expected, as bars from a zero line (right: better). */
export function TeamBars(props: {
  readonly teams: readonly SeasonDraftTeam[];
  readonly names: Names;
}): JSX.Element | null {
  const { teams, names } = props;
  if (teams.length === 0) return null;
  const biggest = Math.max(1, ...teams.map((t) => Math.abs(t.over)));
  const row = 26;
  const height = teams.length * row + 8;
  const summary = `Draft points over expected, best first: ${teams
    .map((t) => `${teamName(names, t.team)} ${signed(t.over)}`)
    .join(", ")}.`;
  return (
    <svg
      class="otv-chart"
      viewBox={`0 0 ${WIDTH} ${height}`}
      role="img"
      aria-label={summary}
      preserveAspectRatio="xMinYMin meet"
    >
      <line x1={MID} x2={MID} y1={0} y2={height} class="otv-axis" />
      {teams.map((team, index) => {
        const bar = barLayout(team.over, biggest);
        const y = 4 + index * row;
        const name = teamName(names, team.team);
        return (
          <g key={team.team}>
            <text x={NAME_ROOM - 8} y={y + 15} text-anchor="end" class="otv-label">
              <title>{name}</title>
              {shortName(name)}
            </text>
            <rect
              x={bar.x}
              y={y + 2}
              width={bar.width}
              height={row - 8}
              rx={3}
              class={team.over >= 0 ? "otv-good" : "otv-bad"}
            />
            <text x={bar.labelX} y={y + 15} text-anchor={bar.anchor} class="otv-value">
              {signed(team.over)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

/** Pick value against slot, with the league's expected curve; points above the curve
 * are steals (amber), below it busts (blue, drawn hollow). */
export function PickScatter(props: { readonly report: SeasonDraftReport }): JSX.Element | null {
  const { report } = props;
  const auction = report.kind === "auction";
  const counted = report.picks;
  if (counted.length === 0) return null;
  const height = 320;
  const pad = { left: 46, right: 12, top: 10, bottom: 34 };
  const last = Math.max(...report.curve.map((c) => c.slot), 1);
  const top = Math.max(10, ...counted.map((p) => p.value), ...report.curve.map((c) => c.expected));
  const x = (slot: number): number =>
    pad.left + ((slot - 1) / Math.max(last - 1, 1)) * (WIDTH - pad.left - pad.right);
  const y = (value: number): number =>
    height - pad.bottom - (value / top) * (height - pad.top - pad.bottom);
  const line = report.curve
    .map(
      (c: SeasonDraftCurvePoint, i) =>
        `${i === 0 ? "M" : "L"}${x(c.slot).toFixed(1)},${y(c.expected).toFixed(1)}`,
    )
    .join(" ");
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(top * f));
  const steals = counted.filter((p) => !p.keeper && p.over > 0).length;
  return (
    <>
      <svg
        class="otv-chart"
        viewBox={`0 0 ${WIDTH} ${height}`}
        role="img"
        aria-label={`Each of the ${counted.length} picks: starting-lineup points it returned against its ${auction ? "price rank" : "draft slot"}. ${steals} picks beat the league's expected curve; the best and worst are listed below.`}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line x1={pad.left} x2={WIDTH - pad.right} y1={y(t)} y2={y(t)} class="otv-grid" />
            <text x={pad.left - 6} y={y(t) + 4} text-anchor="end" class="otv-tick">
              {t}
            </text>
          </g>
        ))}
        <path d={line} class="otv-curve" fill="none" />
        {counted.map((p) => (
          <circle
            key={p.pickNo}
            cx={x(p.slot)}
            cy={y(p.value)}
            r={p.keeper ? 2.5 : 3.5}
            class={p.keeper ? "otv-keeper" : p.over >= 0 ? "otv-dot-good" : "otv-dot-bad"}
          >
            <title>{`${pickText(p, auction)}: ${p.value.toFixed(1)} pts (${signed(p.over)} vs expected)`}</title>
          </circle>
        ))}
        <text
          x={(pad.left + WIDTH - pad.right) / 2}
          y={height - 6}
          text-anchor="middle"
          class="otv-tick"
        >
          {auction ? "Price rank (1 = most expensive)" : "Overall pick"}
        </text>
      </svg>
      <p class="otl-note">
        The side numbers are starting-lineup points. The line is what each slot returned across this
        league. Filled amber dots beat it, hollow blue dots fell short
        {counted.some((p) => p.keeper) ? "; grey dots are keepers" : ""}. Hover a dot for the
        player.
      </p>
    </>
  );
}
