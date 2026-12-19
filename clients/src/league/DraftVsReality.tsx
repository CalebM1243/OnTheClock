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
import { ChartBox, ChartHead, niceTicks, tickText, Note } from "./chartkit";
import { DivergingBars } from "./DivergingBars";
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

/** The finding the team bars show. */
export function draftHeadline(
  teams: readonly SeasonDraftTeam[],
  name: (team: number) => string,
): string {
  const best = teams[0];
  const worst = teams[teams.length - 1];
  if (best === undefined || worst === undefined || teams.length < 2) return "Draft grades";
  return `${name(best.team)} drafted best (${signed(best.over)} points over expected); ${name(worst.team)} worst (${signed(worst.over)})`;
}

/** The finding the pick scatter shows. */
export function scatterHeadline(report: SeasonDraftReport): string {
  const real = report.picks.filter((p) => !p.keeper);
  const steals = real.filter((p) => p.over > 0).length;
  const top = report.steals[0];
  const share = `${steals} of ${real.length} picks beat their slot`;
  return top === undefined ? share : `${share}; the best was ${top.name.replace(/ \d+$/, "")}`;
}

function TeamsCard(props: {
  readonly report: SeasonDraftReport;
  readonly names: Names;
  readonly auction: boolean;
}): JSX.Element {
  const { report, names, auction } = props;
  return (
    <section class="ots-card" aria-labelledby="otv-teams-title">
      <ChartHead
        id="otv-teams-title"
        kicker="Draft grades in hindsight"
        headline={draftHeadline(report.teamDrafts, (t) => teamName(names, t))}
        sub="Points over what each team's draft slots usually return, over the weeks played."
      />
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
      <Note>
        Graded on {report.weeksGraded} played weeks. A pick's value is the starting-lineup points
        his team's draft class lost without him (open spots count as a waiver pickup), whatever
        happened to him after the draft. "Over expected" is that value minus what the same draft
        slot returned across this whole league; the grade compares teams with each other, so an
        average draft is a B. Keepers aren't counted. Hindsight, not a judgment of the pick when it
        was made.
      </Note>
    </section>
  );
}

export function ReportView(props: { readonly report: SeasonDraftReport; readonly names: Names }) {
  const { report, names } = props;
  const auction = report.kind === "auction";
  return (
    <>
      <TeamsCard report={report} names={names} auction={auction} />
      <section class="ots-card" aria-labelledby="otv-chart-title">
        <ChartHead
          id="otv-chart-title"
          kicker="Every pick against its slot"
          headline={scatterHeadline(report)}
          sub="Starting-lineup points each pick returned, by where he was taken."
        />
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

/** Each team's total over expected, as bars from a zero line (right: better). */
export function TeamBars(props: {
  readonly teams: readonly SeasonDraftTeam[];
  readonly names: Names;
}): JSX.Element | null {
  const { teams, names } = props;
  if (teams.length === 0) return null;
  return (
    <DivergingBars
      tone="luck"
      summary={`Draft points over expected, best first: ${teams
        .map((t) => `${teamName(names, t.team)} ${signed(t.over)}`)
        .join(", ")}.`}
      rows={teams.map((t) => ({
        key: t.team,
        name: teamName(names, t.team),
        value: t.over,
        text: signed(t.over),
        detail: [
          { label: "Grade", value: t.grade },
          { label: "Points over expected", value: signed(t.over) },
          { label: "Starting-lineup points", value: t.value.toFixed(1) },
          { label: "Picks", value: String(t.picks) },
        ],
      }))}
    />
  );
}

const SC_H = 340;
const SC_PAD = { left: 52, right: 16, top: 16, bottom: 40 };

/** The pick nearest `slot` among the counted ones (the closest on the x axis). */
function nearestPick(picks: readonly SeasonDraftPick[], slot: number): SeasonDraftPick | null {
  let best: SeasonDraftPick | null = null;
  for (const p of picks)
    if (best === null || Math.abs(p.slot - slot) < Math.abs(best.slot - slot)) best = p;
  return best;
}

/** Pick value against slot, with the league's expected curve; points above the curve
 * are steals (amber), below it busts (blue, drawn hollow). The biggest steal and bust are
 * named on the chart; pointing at it reads the nearest pick. */
export function PickScatter(props: { readonly report: SeasonDraftReport }): JSX.Element | null {
  const { report } = props;
  const auction = report.kind === "auction";
  const counted = report.picks;
  if (counted.length === 0) return null;
  const last = Math.max(...counted.map((p) => p.slot), ...report.curve.map((c) => c.slot), 2);
  const top = Math.max(10, ...counted.map((p) => p.value), ...report.curve.map((c) => c.expected));
  const yTicks = niceTicks(0, top, 4);
  const yMax = Math.max(top, ...yTicks);
  const steals = counted.filter((p) => !p.keeper && p.over > 0).length;
  const biggest = [...counted].filter((p) => !p.keeper).sort((a, b) => b.over - a.over);
  const star = biggest[0];
  const dud = biggest.length > 1 ? biggest[biggest.length - 1] : undefined;
  const summary = `Each of the ${counted.length} picks: starting-lineup points it returned against its ${auction ? "price rank" : "draft slot"}. ${steals} picks beat the league's expected curve; the best and worst are listed below.`;
  return (
    <>
      <ChartBox
        height={SC_H}
        label={summary}
        top={SC_PAD.top}
        bottom={SC_PAD.bottom}
        readout={(px, w) => {
          const span = w - SC_PAD.left - SC_PAD.right;
          const slot = 1 + ((px - SC_PAD.left) / span) * (last - 1);
          const pick = nearestPick(counted, slot);
          if (pick === null || slot < 0.5 || slot > last + 0.5) return null;
          return {
            x: SC_PAD.left + ((pick.slot - 1) / (last - 1)) * span,
            title: pickText(pick, auction),
            rows: [
              { colour: "#ffb224", name: "Points returned", value: pick.value.toFixed(1) },
              { colour: "#a7b1bf", name: "Expected for slot", value: pick.expected.toFixed(1) },
              { colour: "#4d8ff0", name: "Over expected", value: signed(pick.over) },
            ],
          };
        }}
      >
        {(w) => (
          <ScatterMarks
            w={w}
            last={last}
            yMax={yMax}
            yTicks={yTicks}
            report={report}
            auction={auction}
            star={star}
            dud={dud}
          />
        )}
      </ChartBox>
      <p class="otc-axis-title">{auction ? "Price rank (1 = most expensive)" : "Overall pick"}</p>
      <Note>
        Amber dots beat what their slot usually returns; hollow blue dots fell short
        {counted.some((p) => p.keeper) ? "; grey dots are keepers" : ""}. The line is that
        expectation across this league. Point at the chart to read a pick.
      </Note>
    </>
  );
}

function ScatterMarks(props: {
  readonly w: number;
  readonly last: number;
  readonly yMax: number;
  readonly yTicks: readonly number[];
  readonly report: SeasonDraftReport;
  readonly auction: boolean;
  readonly star: SeasonDraftPick | undefined;
  readonly dud: SeasonDraftPick | undefined;
}): JSX.Element {
  const { w, last, yMax, yTicks, report, star, dud } = props;
  const x = (slot: number): number =>
    SC_PAD.left + ((slot - 1) / Math.max(last - 1, 1)) * (w - SC_PAD.left - SC_PAD.right);
  const y = (value: number): number =>
    SC_H - SC_PAD.bottom - (value / yMax) * (SC_H - SC_PAD.top - SC_PAD.bottom);
  const line = report.curve
    .map(
      (c: SeasonDraftCurvePoint, i) =>
        `${i === 0 ? "M" : "L"}${x(c.slot).toFixed(1)},${y(c.expected).toFixed(1)}`,
    )
    .join(" ");
  const xTicks = niceTicks(1, last, Math.max(2, Math.floor(w / 90)));
  const name = (p: SeasonDraftPick): string => p.name.replace(/ \d+$/, "");
  return (
    <>
      {yTicks.map((t) => (
        <g key={t}>
          <line class="otc-grid" x1={SC_PAD.left} x2={w - SC_PAD.right} y1={y(t)} y2={y(t)} />
          <text class="otc-tick" x={SC_PAD.left - 8} y={y(t) + 4} text-anchor="end">
            {tickText(t)}
          </text>
        </g>
      ))}
      {xTicks.map((t) => (
        <text key={t} class="otc-tick" x={x(t)} y={SC_H - SC_PAD.bottom + 18} text-anchor="middle">
          {tickText(t)}
        </text>
      ))}
      <path d={line} class="otv-curve" fill="none" />
      {report.picks.map((p) => (
        <circle
          key={p.pickNo}
          cx={x(p.slot)}
          cy={y(p.value)}
          r={p.keeper ? 3 : 4}
          class={p.keeper ? "otv-keeper" : p.over >= 0 ? "otv-dot-good" : "otv-dot-bad"}
        />
      ))}
      {[star, dud].map((p) =>
        p === undefined ? null : (
          <text
            key={p.pickNo}
            class="otv-callout"
            x={Math.min(Math.max(x(p.slot), 70), w - 70)}
            y={Math.min(
              SC_H - SC_PAD.bottom - 6,
              Math.max(SC_PAD.top + 8, y(p.value) + (p === star ? -12 : 20)),
            )}
            text-anchor="middle"
          >
            {name(p)}
          </text>
        ),
      )}
    </>
  );
}
