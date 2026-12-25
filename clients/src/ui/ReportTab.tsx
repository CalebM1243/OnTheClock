/**
 * The draft report tab: shown once the draft is over. The person's own team first,
 * then the league's power ranking, each team opening to its lineup slot by slot and
 * the market's view of its picks. Everything is text from `core/report-view.ts`.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { ReportSlotRow, ReportTeamRow, ReportView } from "../core/report-view";
import { Empty, Notes } from "./common";

function Grade({ row, big }: { readonly row: ReportTeamRow; readonly big?: boolean }) {
  return (
    <span class="otc-grade display" data-tone={row.gradeTone} data-size={big ? "big" : undefined}>
      <span class="otc-sr">Grade </span>
      {row.grade}
    </span>
  );
}

function Spots({ row }: { readonly row: ReportTeamRow }) {
  if (row.strengths.length === 0 && row.weakSpots.length === 0) return null;
  return (
    <div class="otc-spots">
      {row.strengths.length > 0 ? (
        <span class="otc-spot" data-tone="strong">
          <b>Strong:</b> {row.strengths.join(", ")}
        </span>
      ) : null}
      {row.weakSpots.length > 0 ? (
        <span class="otc-spot" data-tone="weak">
          <b>Thin:</b> {row.weakSpots.join(", ")}
        </span>
      ) : null}
    </div>
  );
}

/** What a league counts by: weekly games and playoffs, or, where the lowest score goes out
 * each week, how much of the league a team beats (#1627). */
interface Counts {
  readonly guillotine: boolean;
  readonly weeks: number;
}

const BEATS = "Beats, in a week";

function Odds({ row, guillotine }: { readonly row: ReportTeamRow; readonly guillotine: boolean }) {
  if (guillotine) {
    return (
      <dl class="otc-odds-grid">
        <div>
          <dt>Of the league beaten in a week</dt>
          <dd class="num">{row.winRate}</dd>
        </div>
        <div>
          <dt>Place by points (80%)</dt>
          <dd class="num">{row.finish}</dd>
        </div>
      </dl>
    );
  }
  return (
    <dl class="otc-odds-grid">
      <div>
        <dt>Weekly wins</dt>
        <dd class="num">{row.winRate}</dd>
      </div>
      {row.playoffs !== null ? (
        <div>
          <dt>Playoffs</dt>
          <dd class="num">{row.playoffs}</dd>
        </div>
      ) : null}
      {row.title !== null ? (
        <div>
          <dt>Title</dt>
          <dd class="num">{row.title}</dd>
        </div>
      ) : null}
      <div>
        <dt>Finish (80%)</dt>
        <dd class="num">{row.finish}</dd>
      </div>
    </dl>
  );
}

function LineupTable({
  lineup,
  name,
}: {
  readonly lineup: readonly ReportSlotRow[];
  readonly name: string;
}) {
  return (
    <table class="otc-lineup">
      <caption class="otc-sr">{`${name}: lineup slot by slot against the league`}</caption>
      <thead>
        <tr>
          <th scope="col">Slot</th>
          <th scope="col">Player</th>
          <th scope="col">Points</th>
          <th scope="col">League</th>
        </tr>
      </thead>
      <tbody>
        {lineup.map((slot) => (
          <tr key={slot.key} data-tone={slot.tone ?? undefined}>
            <th scope="row">{slot.label}</th>
            <td>{slot.player}</td>
            <td class="num">{slot.points}</td>
            <td class="num">
              {slot.rank}
              {slot.tone === "strong" ? <span class="otc-sr"> (a strength)</span> : null}
              {slot.tone === "weak" ? <span class="otc-sr"> (a weak spot)</span> : null}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Details({ row, counts }: { readonly row: ReportTeamRow; readonly counts: Counts }) {
  return (
    <div class="otc-report-details">
      <Odds row={row} guillotine={counts.guillotine} />
      <p class="otc-report-line">
        Projected {row.points} points{" "}
        {counts.guillotine ? `if it played all ${counts.weeks} weeks` : "in the regular season"}{" "}
        (80% of seasons: {row.pointsRange}).
      </p>
      <Spots row={row} />
      <LineupTable lineup={row.lineup} name={row.name} />
      {row.market !== null ? <p class="otc-report-line">Market: {row.market}.</p> : null}
      {row.bestValue !== null ? <p class="otc-report-line">{row.bestValue}</p> : null}
      {row.reach !== null ? <p class="otc-report-line">{row.reach}</p> : null}
      {row.missing !== null ? <p class="otc-report-line">{row.missing}</p> : null}
    </div>
  );
}

function MyTeam(props: {
  readonly row: ReportTeamRow;
  readonly headline: string;
  readonly caveat: string | null;
  readonly counts: Counts;
}) {
  const { row, headline, caveat } = props;
  return (
    <section class="otc-report-mine" aria-label="Your team">
      <div class="otc-report-mine-top">
        <Grade row={row} big />
        <div class="otc-report-mine-text">
          <span class="otc-label">Your team</span>
          <span class="otc-report-mine-name">{row.name}</span>
          <span class="otc-report-mine-sub">{headline}</span>
        </div>
      </div>
      <Details row={row} counts={props.counts} />
      {/* After the numbers: what to make of them, once they have been read. */}
      {caveat === null ? null : <p class="otc-report-caveat">{caveat}</p>}
    </section>
  );
}

function TeamLine({ row, counts }: { readonly row: ReportTeamRow; readonly counts: Counts }) {
  const [open, setOpen] = useState(false);
  const id = `otc-report-team-${row.key}`;
  return (
    <li class="otc-report-team" data-mine={row.mine ? "true" : undefined}>
      <button
        type="button"
        class="otc-report-row"
        aria-expanded={open ? "true" : "false"}
        aria-controls={id}
        onClick={() => setOpen(!open)}
      >
        <span class="otc-report-rank num">{row.rank}</span>
        <Grade row={row} />
        <span class="otc-report-name">
          {row.name}
          {row.mine ? <span class="otc-badge">You</span> : null}
        </span>
        <span class="otc-report-stat num">
          <span class="otc-sr">
            {counts.guillotine
              ? `${BEATS} `
              : row.playoffs === null
                ? "Weekly wins "
                : "Playoff odds "}
          </span>
          {row.playoffs ?? row.winRate}
        </span>
      </button>
      {open ? (
        <div id={id}>
          <Details row={row} counts={counts} />
        </div>
      ) : null}
    </li>
  );
}

function CopyButton({ text }: { readonly text: string }) {
  const [said, setSaid] = useState("");
  const copy = (): void => {
    const clipboard = typeof navigator === "undefined" ? undefined : navigator.clipboard;
    if (clipboard === undefined) {
      setSaid("Copying isn't available here.");
      return;
    }
    clipboard.writeText(text).then(
      () => setSaid("Copied the power ranking."),
      () => setSaid("Couldn't copy: the browser said no."),
    );
  };
  return (
    <div class="otc-report-share">
      <button type="button" class="otc-btn" onClick={copy}>
        Copy as text
      </button>
      <span class="otc-report-said" role="status">
        {said}
      </span>
    </div>
  );
}

export function ReportTab({ report }: { readonly report: ReportView }): JSX.Element {
  if (report.status !== "ready") {
    return <Empty busy={report.status === "waiting"}>{report.message}</Empty>;
  }
  const hasPlayoffs = report.rows.some((row) => row.playoffs !== null);
  return (
    <div class="otc-fade">
      {report.mine !== null && report.headline !== null ? (
        <MyTeam
          row={report.mine}
          headline={report.headline}
          caveat={report.caveat}
          counts={report}
        />
      ) : null}
      <section aria-label="Power ranking">
        <div class="otc-report-head">
          <span class="otc-label">Power ranking</span>
          <span class="otc-label">
            {report.guillotine ? BEATS : hasPlayoffs ? "Playoffs" : "Weekly wins"}
          </span>
        </div>
        <ol class="otc-report-list">
          {report.rows.map((row) => (
            <TeamLine row={row} counts={report} key={row.key} />
          ))}
        </ol>
      </section>
      <CopyButton text={report.shareText} />
      <Notes notes={report.notes} />
    </div>
  );
}
