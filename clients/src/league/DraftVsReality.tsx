/**
 * The league's draft against what the players really scored: each pick's value (the
 * starting-lineup points its drafter's class lost without him) against what that
 * draft slot returned across the league, and a hindsight grade per team.
 */
import { Problem } from "../site/Problem";
import { BeforeWeekOne } from "./BeforeWeekOne";
import { Stale } from "./Stale";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { SeasonDraftCurvePoint, SeasonDraftPick, SeasonDraftReport } from "../core/api.gen";
import { Pic } from "../ui/pics";
import { TeamDisc } from "../site/TeamDisc";
import { ChartBox } from "./chartkit";
import { More } from "./More";
import { ShowAll } from "./ShowAll";
import { Figure, TeamRow, toneOf } from "./TeamRow";
import { markMine, teamLabel, type TeamNames } from "./names";
import { loadDraftReport, type LoadedDraft } from "./draft-load";
import type { DraftPickResult } from "./recap-text";
import type { LeagueFetch, Platform } from "./load";
import { Loading } from "./Loading";
import { NeedsKey } from "./NeedsKey";
import { useMoreLines } from "./more-facts";
import { draftLine } from "./more-lines";
import { plural } from "./plural";

export interface DraftVsRealityProps {
  readonly username?: string | undefined;
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly onKey: (key: string) => void;
}

type Names = TeamNames;

export const teamName = teamLabel;

export function signed(value: number): string {
  const text = value.toFixed(1);
  return value > 0 ? `+${text}` : text;
}

/** "pick 14" or, in an auction, "$42". */
function pickWhere(pick: SeasonDraftPick, auction: boolean): string {
  return auction && pick.amount !== null ? `$${pick.amount}` : `pick\u00a0${pick.pickNo}`;
}

/** "Name (RB), pick 14" or, in an auction, "Name (RB), $42". */
export function pickText(pick: SeasonDraftPick, auction: boolean): string {
  const position = pick.position === null ? "" : ` (${pick.position})`;
  return `${pick.name}${position}, ${pickWhere(pick, auction)}`;
}

/** The short form for a team's row: "Star Back, pick 14", or "Star Back, $12". */
function pickShort(pick: SeasonDraftPick, auction: boolean): string {
  return `${pick.name}, ${pickWhere(pick, auction)}`;
}

/** Said in place of a grade, for a team that drafted nobody we rate. */
const UNGRADED = "Not graded: only defenders drafted";

/** The picks as the season recap's draft awards take them (keepers and players we don't
 * rate left out). */
export function recapDraft(report: SeasonDraftReport): DraftPickResult[] {
  return report.picks
    .filter((p) => !p.keeper && p.unrated !== true)
    .map((p) => ({
      team: teamName(report.teamNames, p.team),
      teamNo: p.team,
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
  username?: string,
): DraftPickResult[] | undefined {
  const [draft, setDraft] = useState<DraftPickResult[] | undefined>(undefined);
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    setDraft(undefined);
    void loadDraftReport(fetch, serverUrl, token, platform, leagueId, undefined, username).then(
      (result) => {
        if (live && result.kind === "ok") setDraft(recapDraft(result.report));
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, wanted, username]);
  return draft;
}

export function DraftVsReality(props: DraftVsRealityProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, username } = props;
  const [loaded, setLoaded] = useState<LoadedDraft | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadDraftReport(fetch, serverUrl, token, platform, leagueId, undefined, username).then(
      (result) => {
        if (live) setLoaded(result);
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, attempt]);
  useMoreLines(leagueId, loaded?.kind === "ok" ? { draft: draftLine(loaded.report) } : undefined);
  if (loaded === null) return <Loading>Grading your league's draft…</Loading>;
  if (loaded.kind === "needs-key") {
    return <NeedsKey wrongKey={loaded.wrongKey} />;
  }
  if (loaded.kind === "stale") {
    return loaded.waiting === true ? (
      <BeforeWeekOne page="draft" message={loaded.message} />
    ) : (
      <Stale message={loaded.message} />
    );
  }
  if (loaded.kind !== "ok") {
    return (
      <Problem
        page
        what="your draft picks"
        message={loaded.message}
        onRetry={() => setAttempt((n) => n + 1)}
      />
    );
  }
  const { report } = loaded;
  return <ReportView report={report} names={markMine(report.teamNames, report.myTeam)} />;
}

/** Every team's grade, points over expected, and its best and worst pick. */
function TeamGrades(props: {
  readonly report: SeasonDraftReport;
  readonly names: Names;
  readonly auction: boolean;
}): JSX.Element {
  const { report, names, auction } = props;
  return (
    <ol class="otl-teams otv-teams">
      {report.teamDrafts.map((team) => (
        <li key={team.team}>
          <TeamRow
            team={team.team}
            name={teamName(names, team.team)}
            place={team.grade === "" ? "" : team.rank}
            right={
              team.grade === "" ? undefined : (
                <Figure under={`${signed(team.over)} pts`}>
                  <span class="otv-grade" data-grade={team.grade.slice(0, 1)}>
                    {team.grade}
                  </span>
                </Figure>
              )
            }
          >
            {team.grade === "" && <span class="otl-team-sub">{UNGRADED}</span>}
            {team.outWeek !== undefined && team.outWeek !== null && (
              <span class="otl-team-sub">Out in week {team.outWeek}</span>
            )}
            {team.best !== null && (
              <span class="otl-team-sub">
                Best: <span class="otv-pick">{pickShort(team.best, auction)}</span>
              </span>
            )}
            {team.worst !== null && (
              <span class="otl-team-sub">
                Worst: <span class="otv-pick">{pickShort(team.worst, auction)}</span>
              </span>
            )}
          </TeamRow>
        </li>
      ))}
    </ol>
  );
}

export function ReportView(props: { readonly report: SeasonDraftReport; readonly names: Names }) {
  const { report, names } = props;
  const auction = report.kind === "auction";
  const unrated = report.picks.filter((p) => p.unrated === true);
  return (
    <div class="otl-page" data-cols="">
      <div class="otl-col">
        <section class="ots-card otl-topcard" aria-labelledby="otv-teams-title">
          <h2 id="otv-teams-title" data-page-heading>
            Draft grades in hindsight
          </h2>
          {report.onlySeason && <p class="otl-note">For the {report.onlySeason} season only.</p>}
          <TeamGrades report={report} names={names} auction={auction} />
          <More label="How the grades work">
            <p class="otl-note">
              Graded on {plural(report.weeksGraded, "played week")}. A pick's value is the
              starting-lineup points his team's draft class lost without him (open spots count as a
              waiver pickup), whatever happened to him after the draft. The points beside a grade
              are "over expected": that value minus what the same draft slot returned across this
              whole league; the grade compares teams with each other, so an average draft is a B.
              Keepers aren't counted.
              {unrated.length > 0 && " Neither are defenders: we don't rate them."}
              {report.teamDrafts.some((t) => t.outWeek) &&
                " A team that was knocked out is graded on the weeks it was in, against the same share of what its picks returned."}{" "}
              Hindsight, not a judgment of the pick when it was made.
            </p>
          </More>
        </section>
      </div>
      <div class="otl-col">
        <section class="ots-card" aria-labelledby="otv-steals-title">
          <h2 id="otv-steals-title">Biggest steals</h2>
          <PickList picks={report.steals} names={names} auction={auction} what="steals" />
        </section>
        <section class="ots-card" aria-labelledby="otv-busts-title">
          <h2 id="otv-busts-title">Biggest busts</h2>
          <PickList picks={report.busts} names={names} auction={auction} what="busts" />
        </section>
        {report.roundBests.length > 0 && (
          <details class="ots-card otl-foldcard">
            <summary>{auction ? "Best value by price tier" : "Best value by round"}</summary>
            <ol class="otl-teams otv-picks">
              {report.roundBests.map((row) => (
                <PickRow
                  key={row.round}
                  pick={row.best}
                  round={auction ? "Tier" : "Round"}
                  names={names}
                  auction={auction}
                />
              ))}
            </ol>
          </details>
        )}
        <section class="ots-card" aria-labelledby="otv-chart-title">
          <h2 id="otv-chart-title">Every pick against what it cost</h2>
          <PickScatter report={report} />
        </section>
        {unrated.length > 0 && (
          <details class="ots-card otl-foldcard">
            <summary>{plural(unrated.length, "pick")} not rated</summary>
            <ol class="otl-teams otv-picks">
              {unrated.map((pick) => (
                <PickRow key={pick.pickNo} pick={pick} names={names} auction={auction} />
              ))}
            </ol>
          </details>
        )}
      </div>
    </div>
  );
}

/** One pick: his face, who took him where, and his points against what the slot returns. */
function PickRow(props: {
  readonly pick: SeasonDraftPick;
  /** The round or price tier it was the best of. */
  readonly round?: string;
  readonly names: Names;
  readonly auction: boolean;
}): JSX.Element {
  const { pick, names, round } = props;
  const team = teamName(names, pick.team);
  const player = {
    playerId: pick.playerId ?? "",
    name: pick.name,
    position: pick.position,
    team: pick.club ?? null,
  };
  return (
    <li class="ot-taps">
      {round !== undefined && (
        <span class="otl-place">
          <span class="otl-sr">{round} </span>
          {pick.round}
        </span>
      )}
      <Pic player={player} />
      <span class="otl-team-words">
        <strong class="otl-team-name">{pick.name}</strong>{" "}
        <span class="otl-team-sub otv-by">
          <span class="otl-whole">{pickWhere(pick, props.auction).replace(/^p/, "P")}</span> ·{" "}
          <TeamDisc team={pick.team} name={team.replace(/ \(you\)$/, "")} size="s" />
          <span class="otv-by-team" title={team}>
            {team}
          </span>
        </span>
      </span>{" "}
      {pick.unrated === true ? (
        <span class="otl-team-sub">Not rated</span>
      ) : (
        <Figure
          tone={toneOf(pick.over)}
          under={`${Math.round(pick.value)}\u00a0pts, ${Math.round(pick.expected)}\u00a0usual`}
        >
          {signed(pick.over)}
        </Figure>
      )}
    </li>
  );
}

/** The most of a kind shown before "Show all". */
const TOP_PICKS = 3;

function PickList(props: {
  readonly picks: readonly SeasonDraftPick[];
  readonly what: string;
  readonly names: Names;
  readonly auction: boolean;
}): JSX.Element {
  if (props.picks.length === 0) return <p>No {props.what} yet.</p>;
  return (
    <ShowAll items={props.picks} what={props.what} first={TOP_PICKS}>
      {(shown) => (
        <ol class="otl-teams otv-picks">
          {shown.map((pick) => (
            <PickRow key={pick.pickNo} pick={pick} names={props.names} auction={props.auction} />
          ))}
        </ol>
      )}
    </ShowAll>
  );
}

/** Pick value against slot, with the league's expected curve; points above the curve
 * are steals (green), below it busts (red, drawn hollow). */
export function PickScatter(props: { readonly report: SeasonDraftReport }): JSX.Element | null {
  const { report } = props;
  const auction = report.kind === "auction";
  const counted = report.picks.filter((p) => p.unrated !== true);
  if (counted.length === 0) return null;
  const height = 320;
  const pad = { left: 46, right: 12, top: 10, bottom: 34 };
  const last = Math.max(...report.curve.map((c) => c.slot), 1);
  const top = Math.max(10, ...counted.map((p) => p.value), ...report.curve.map((c) => c.expected));
  const xIn =
    (width: number) =>
    (slot: number): number =>
      pad.left + ((slot - 1) / Math.max(last - 1, 1)) * (width - pad.left - pad.right);
  const y = (value: number): number =>
    height - pad.bottom - (value / top) * (height - pad.top - pad.bottom);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(top * f));
  const steals = counted.filter((p) => !p.keeper && p.over > 0).length;
  return (
    <>
      <ChartBox
        height={height}
        label={`Each of the ${counted.length} ${counted.length < report.picks.length ? "rated " : ""}picks: starting-lineup points it returned against its ${auction ? "price rank" : "draft slot"}. ${steals} picks beat the league's expected curve; the best and worst are listed below.`}
      >
        {(width) => {
          const x = xIn(width);
          const line = report.curve
            .map(
              (c: SeasonDraftCurvePoint, i) =>
                `${i === 0 ? "M" : "L"}${x(c.slot).toFixed(1)},${y(c.expected).toFixed(1)}`,
            )
            .join(" ");
          return (
            <>
              {ticks.map((t) => (
                <g key={t}>
                  <line x1={pad.left} x2={width - pad.right} y1={y(t)} y2={y(t)} class="otv-grid" />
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
                x={(pad.left + width - pad.right) / 2}
                y={height - 6}
                text-anchor="middle"
                class="otv-tick"
              >
                {auction ? "Price rank (1 = most expensive)" : "Overall pick"}
              </text>
            </>
          );
        }}
      </ChartBox>
      <p class="otl-note">
        The side numbers are starting-lineup points. The line is what each slot returned across this
        league. Filled green dots beat it, hollow red dots fell short
        {counted.some((p) => p.keeper) ? "; grey dots are keepers" : ""}. Hover or touch a dot for
        the player.
      </p>
    </>
  );
}
