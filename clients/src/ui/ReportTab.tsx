/**
 * The draft report tab: shown once the draft is over. The person's own team first,
 * then the league's power ranking, each team opening to its lineup slot by slot and
 * the market's view of its picks. Everything is text from `core/report-view.ts`.
 */
import { createContext, type FunctionComponent, type JSX } from "preact";
import { useContext, useEffect, useRef, useState } from "preact/hooks";

import type { OwnGrade } from "../core/grade-card";
import type { ReportPick, ReportSlotRow, ReportTeamRow, ReportView } from "../core/report-view";
import { SpentBar } from "./AuctionFloor";
import { Empty, Notes } from "./common";
import { byeOf } from "../core/byes";
import { LeftOver } from "./LeftOver";
import { ByesContext, Face, TeamPlayersContext } from "./MyTeam";
import { PlayerPic } from "./PlayerPic";
import { StealsReaches } from "./StealsReaches";
import { YourPicks } from "./YourPicks";
import { PicksCredit } from "../site/PicksCredit";
import { Pos } from "./words";

/** What a page adds under the person's own team (the website's "Did we call it?"); the
 * extension adds nothing. */
export const ReportExtraContext = createContext<JSX.Element | null>(null);

function Grade({ row, big }: { readonly row: ReportTeamRow; readonly big?: boolean }) {
  return (
    <span class="otc-grade display" data-tone={row.gradeTone} data-size={big ? "big" : undefined}>
      <span class="otc-sr">Grade </span>
      {row.grade}
    </span>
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
          <dt>Place by points, 8 seasons in 10</dt>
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
        <dt>Finish, 8 seasons in 10</dt>
        <dd class="num">{row.finish}</dd>
      </div>
    </dl>
  );
}

/** The longest slot name may go on two lines, between its two words. */
function breakable(label: string): JSX.Element {
  const [before, after] = label.split("SUPERFLEX");
  if (before === undefined || after === undefined) return <>{label}</>;
  return (
    <>
      {before}SUPER
      <wbr />
      FLEX{after}
    </>
  );
}

const TONES = { strong: "Strong", weak: "Thin" } as const;

/** Who fills a spot, as in My team: his picture, name, position and team. */
function Who({ slot }: { readonly slot: ReportSlotRow }) {
  const { who } = slot;
  return (
    <span class="otc-lineup-who">
      {who !== null ? (
        <Face player={who} size="s" />
      ) : slot.open ? (
        <span class="otc-sheet-hole" aria-hidden="true" />
      ) : null}
      <span class="otc-lineup-words">
        <span class="otc-lineup-name">{slot.player}</span>
        {who === null ? null : (
          <span class="otc-lineup-sub">
            {slot.spot !== null ? null : <Pos position={who.position} />}
            {who.team === null ? null : <span>{who.team}</span>}
          </span>
        )}
      </span>
    </span>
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
      <caption class="otc-sr">{`${name}: each lineup spot against the league`}</caption>
      <thead class="otc-sr">
        <tr>
          <th scope="col">Lineup spot</th>
          <th scope="col">Player</th>
          <th scope="col">Projected points, and place in the league</th>
        </tr>
      </thead>
      <tbody>
        {lineup.map((slot) => (
          <tr key={slot.key}>
            <th scope="row" class="otc-pos" data-pos={slot.spot ?? ""}>
              {breakable(slot.label)}
            </th>
            <td>
              <Who slot={slot} />
            </td>
            <td class="num">
              <b>{slot.points}</b> <span>{slot.rank}</span>{" "}
              {/* Drawn when empty too, which keeps the places in one column on a laptop. */}
              <i data-tone={slot.tone ?? undefined}>
                {slot.tone === null ? null : TONES[slot.tone]}
              </i>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The best value, or the biggest reach. */
function MarketRow({ pick }: { readonly pick: ReportPick }) {
  return (
    <li>
      <Face player={pick.player} size="s" />
      <span class="otc-lineup-words">
        <span class="otc-lineup-sub">{pick.what}</span>
        <span class="otc-lineup-name">{pick.player.name}</span>
      </span>
      <span class="otc-report-paid num">{pick.words}</span>
    </li>
  );
}

function Details(props: { readonly row: ReportTeamRow; readonly counts: Counts }) {
  const { row, counts } = props;
  const picks = [row.bestValue, row.reach].filter((pick) => pick !== null);
  return (
    <div class="otc-report-details">
      <Odds row={row} guillotine={counts.guillotine} />
      <p class="otc-report-line">
        Projected {row.points} points{" "}
        {counts.guillotine ? `if it played all ${counts.weeks} weeks` : "in the regular season"} (
        {row.pointsRange} in 8 seasons of 10).
      </p>
      <LineupTable lineup={row.lineup} name={row.name} />
      {row.market !== null ? (
        <p class="otc-report-line">All picks together: {row.market}.</p>
      ) : null}
      {picks.length === 0 ? null : (
        <ul class="otc-report-picks">
          {picks.map((pick) => (
            <MarketRow pick={pick} key={pick.what} />
          ))}
        </ul>
      )}
      {row.missing !== null ? <p class="otc-report-line">{row.missing}</p> : null}
    </div>
  );
}

/** Everything about how the grades are made and how far to trust them. */
function How({ how }: { readonly how: readonly string[] }) {
  return (
    <details class="otc-why otc-report-how">
      <summary>How the grades work</summary>
      <Notes notes={how} />
    </details>
  );
}

/** What a practice draft calls the person's team: said once, not beside "Your team". */
const YOU = "You";

/** On from a finished draft to the season: the card's main button. */
function SeeTeam({ teamPage }: { readonly teamPage: string | null }) {
  return teamPage === null ? null : (
    <a class="otc-btn" data-primary="true" href={teamPage}>
      See your team
    </a>
  );
}

type Share = FunctionComponent<{ own: OwnGrade; onClose: () => void }>;

/** "See your team" and "Share my grade", side by side. The card's code is fetched at the first press (the extension has it
 * packed in); if that fails the tab says so and stays as it was. */
function Actions(props: { readonly own: OwnGrade | null; readonly teamPage: string | null }) {
  const { own, teamPage } = props;
  const [open, setOpen] = useState<Share | null>(null);
  const [failed, setFailed] = useState(false);
  const Open = open;
  const button = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  // The card takes the button's place: back to the button once the card is closed.
  useEffect(() => {
    if (wasOpen.current && open === null) button.current?.focus();
    wasOpen.current = open !== null;
  }, [open]);
  const press = (): void => {
    setFailed(false);
    import("../share/GradeShare").then(
      (m) => setOpen(() => m.GradeShare),
      () => setFailed(true),
    );
  };
  if (Open !== null && own !== null) return <Open own={own} onClose={() => setOpen(null)} />;
  if (own === null && teamPage === null) return null;
  return (
    <div class="otc-report-share">
      <SeeTeam teamPage={teamPage} />
      {own === null ? null : (
        <button ref={button} type="button" class="otc-btn" onClick={press}>
          Share my grade
        </button>
      )}
      {failed ? (
        <span class="otc-report-said" role="alert">
          The share card didn't load. Try again.
        </span>
      ) : null}
    </div>
  );
}

/** A dynasty team is built for years, so say which one the grades are for. */
function OnlySeason({ season }: { readonly season: string | null }) {
  if (season === null) return null;
  return <span class="otc-report-mine-sub">For the {season} season only.</span>;
}

function MyTeam(props: {
  readonly row: ReportTeamRow;
  readonly report: ReportView;
  readonly teamPage: string | null;
}) {
  const { row, report } = props;
  return (
    <section class="otc-report-mine" aria-label="Your team">
      <div class="otc-report-mine-top">
        <Grade row={row} big />
        <div class="otc-report-mine-text">
          {row.name === YOU ? null : <span class="otc-label">Your team</span>}
          <span class="otc-report-mine-name">{row.name === YOU ? "Your team" : row.name}</span>
          <span class="otc-report-mine-sub">{report.headline}</span>
          <OnlySeason season={report.onlySeason} />
        </div>
      </div>
      <SpentBar money={report.spent ?? null} />
      <Details row={row} counts={report} />
      <Actions own={report.gradeCard} teamPage={props.teamPage} />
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
          {row.mine && row.name !== "You" ? <span class="otc-badge">You</span> : null}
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

function NobodyTook({ report }: { readonly report: ReportView }) {
  const byes = useContext(ByesContext);
  const name = useContext(TeamPlayersContext)?.name;
  return (
    <LeftOver
      rows={report.left}
      face={(player) => <PlayerPic player={player} source="sleeper" size="s" />}
      {...(name ? { name } : {})}
      bye={(team) => byeOf(byes, report.season, team)}
    />
  );
}

/** The league's side: the power ranking, then who went early and late. */
function League({ report }: { readonly report: ReportView }) {
  const hasPlayoffs = report.rows.some((row) => row.playoffs !== null);
  return (
    <div class="otc-report-league">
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
      <StealsReaches report={report} />
      <CopyButton text={report.shareText} />
    </div>
  );
}

export function ReportTab(props: {
  readonly report: ReportView;
  /** The league's page, for a draft that belongs to one; left out, no way there. */
  readonly teamPage?: string | null;
}): JSX.Element {
  const { report } = props;
  if (report.status !== "ready") {
    return <Empty busy={report.status === "waiting"}>{report.message}</Empty>;
  }
  return (
    <div class="otc-fade otc-report">
      {/* Where the report is wide, the person's team stands beside the league. */}
      <div class="otc-report-cols" data-mine={report.mine === null ? undefined : "true"}>
        {report.mine !== null ? (
          <MyTeam row={report.mine} report={report} teamPage={props.teamPage ?? null} />
        ) : (
          <OnlySeason season={report.onlySeason} />
        )}
        {useContext(ReportExtraContext)}
        <YourPicks reportKey={report.key} />
        <NobodyTook report={report} />
        <League report={report} />
      </div>
      <PicksCredit from={report.picksFrom} class="otc-report-line" />
      <Notes notes={report.notes} />
      <How how={report.how} />
    </div>
  );
}
