/**
 * The pre-draft scouting report: for the league chosen in "Your league" (a Sleeper or Yahoo
 * league, or an ESPN league the extension sent from its league page), see each leaguemate's draft habits from the
 * league's past drafts (only the ones that repeat year to year) and, for Sleeper, who
 * the model expects them to take in rounds 1-2. Read-only.
 */
import { Locked, SignInPage, useSignedOut } from "../site/SignInGate";
import { Problem } from "../site/Problem";
import type { JSX } from "preact";
import { createContext } from "preact";
import { useContext, useEffect, useState } from "preact/hooks";

import type { EarlyPick, LeaguemateReport, LikelyPick, ScoutingReport } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { ageText, type LeagueFetch } from "../league/load";
import { Loading } from "../league/Loading";
import { DraftsOnly } from "../site/DraftsOnly";
import { LeagueBar } from "../site/LeagueBar";
import { loadSetupWithLeague } from "../site/league-link";
import { lastSeasonLine } from "../site/last-season";
import { practiceHref } from "../site/practice-link";
import { loadScouting, shareText, type Platform, type Scouted } from "./load";
import { shortHabits } from "./short-habit";
import { FirstPicks, firstPicksOf } from "./FirstPicks";
import { TeamDisc } from "../site/TeamDisc";
import { EmptyState } from "../site/PageTitle";
import { Empty } from "../site/Empty";
import { PageHeader } from "../site/PageHeader";
import { GetExtension } from "../ui/GetExtension";
import { PlayerPic } from "../ui/PlayerPic";
import { PlayerOpener, Tap, type TapPlayer } from "../player/Tap";
import { teamWash } from "../ui/team-colors";
import { SiteFooter } from "../ui/SiteNav";
import { mateLeague } from "../mates/load";
import { MateNote } from "../mates/MateNote";
import { Questions } from "../mates/Questions";
import { useMates, type Mates } from "../mates/use-mates";
import { saidWords } from "../mates/words";

export interface ScoutingAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  /** Milliseconds since 1970 (tests pass a fixed clock). */
  readonly now?: () => number;
}

export function ScoutingApp(props: ScoutingAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState(() => loadSetupWithLeague(storage));
  const [locked, setLocked] = useState<boolean | null>(null);
  const signedOut = useSignedOut(token, locked !== null);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setSetup(loadSetupWithLeague(storage));
    setToken(key);
    setLocked(null);
  };
  const [choose, setChoose] = useState(0);
  const { source } = setup;
  if (signedOut) {
    return <SignInPage page="scouting" wrongKey={locked === true} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PageHeader
          page="scouting"
          heading="Scouting"
          line={
            source.kind === "yahoo"
              ? "How the people in your league draft."
              : "How the people in your league draft, and who they may take first."
          }
        />
        <LeagueBar
          setup={setup}
          onChange={setSetup}
          storage={storage}
          serverUrl={props.serverUrl}
          token={token}
          fetch={props.fetch}
          choose={choose}
          lastSeason
        />
        <DraftsOnly setup={setup} storage={storage} />
        {source.kind === "typed" ? (
          <section class="ots-card osc-summary" data-plain="rule">
            <EmptyState>
              <p>
                Choose your league above (a Sleeper league link, or an ESPN league the extension
                read) and its leaguemates' draft habits show here.
                <GetExtension />
              </p>
            </EmptyState>
          </section>
        ) : (
          <Scout
            {...props}
            token={token}
            onKey={useKey}
            onLock={setLocked}
            platform={source.kind}
            leagueId={source.id}
            mySlot={setup.settingsRead && setup.slot > 0 ? setup.slot : null}
            onChoose={() => setChoose((n) => n + 1)}
          />
        )}
        <SiteFooter />
      </PlayerOpener>
    </div>
  );
}

interface PartProps extends ScoutingAppProps {
  readonly token: string;
  readonly onKey: (key: string) => void;
  /** Opens the league row's Change panel. */
  readonly onChoose: () => void;
}

interface ScoutProps extends PartProps {
  readonly platform: Platform;
  readonly leagueId: string;
  /** The person's own first-round spot, when this league's settings told it. */
  readonly mySlot: number | null;
  readonly onLock: (wrongKey: boolean) => void;
}

/** One league's report, read again when the league or key changes. */
function useScouting(
  props: PartProps,
  platform: Platform,
  leagueId: string,
  attempt: number,
): Scouted | null {
  const { fetch, serverUrl, token } = props;
  const [scouted, setScouted] = useState<Scouted | null>(null);
  useEffect(() => {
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

/** The person's own notes on these leaguemates (#3047); null where there are none to write. */
const MatesContext = createContext<Mates | null>(null);

/** The report's place, with the person's notes on its teams once the report is here (an
 * ESPN league's teams are only known to the server from then on). */
function Scout(props: ScoutProps): JSX.Element {
  const [ready, setReady] = useState(false);
  const server = { fetch: props.fetch, serverUrl: props.serverUrl };
  const league = mateLeague(props.platform, props.leagueId);
  const mates = useMates({ ...server, token: props.token }, ready ? league : null);
  return (
    <MatesContext.Provider value={mates.notes === null ? null : mates}>
      <ScoutReport {...props} onReady={setReady} />
    </MatesContext.Provider>
  );
}

/** The chosen league's report. A Sleeper one is made on request; an ESPN one is the
 * report the server kept from the extension's last read of the league page. */
function ScoutReport(props: ScoutProps & { readonly onReady: (ready: boolean) => void }) {
  const [attempt, setAttempt] = useState(0);
  const scouted = useScouting(props, props.platform, props.leagueId, attempt);
  const ready = scouted?.kind === "ok";
  useEffect(() => props.onReady(ready), [ready]);
  if (scouted?.kind === "ok" && scouted.report.leaguemates.every((m) => m.seasons === 0)) {
    return <NoPast {...props} report={scouted.report} />;
  }
  if (scouted?.kind === "problem" && scouted.notYet) {
    return (
      <Empty
        heading="No scouting report yet"
        headingId="osc-empty-title"
        action={{
          label: "Practice against this league",
          href: practiceHref(props.platform, props.leagueId),
        }}
        link={{ label: "Look again", onClick: () => setAttempt((n) => n + 1) }}
      >
        {scouted.message}
      </Empty>
    );
  }
  return (
    <Body
      scouted={scouted}
      waiting={
        props.platform !== "espn"
          ? "Reading past drafts, up to half a minute…"
          : "Loading the report…"
      }
      timed={props.platform !== "espn"}
      onLock={props.onLock}
      onRetry={() => setAttempt((n) => n + 1)}
      now={props.now}
      mySlot={props.mySlot}
    />
  );
}

function Body(props: {
  readonly scouted: Scouted | null;
  readonly waiting: string;
  /** The waiting sentence says how long it takes. */
  readonly timed?: boolean;
  readonly onLock: (wrongKey: boolean) => void;
  readonly onRetry: () => void;
  readonly now?: (() => number) | undefined;
  readonly mySlot: number | null;
}): JSX.Element {
  const { scouted } = props;
  if (scouted === null) {
    return (
      <Loading shape="card" timed={props.timed}>
        {props.waiting}
      </Loading>
    );
  }
  if (scouted.kind === "needs-key") {
    return <Locked wrongKey={scouted.wrongKey} onLock={props.onLock} />;
  }
  if (scouted.kind === "problem") {
    return (
      <Problem page what="the scouting report" message={scouted.message} onRetry={props.onRetry} />
    );
  }
  return <Report report={scouted.report} now={(props.now ?? Date.now)()} mySlot={props.mySlot} />;
}

/** "Read from ESPN 3 h ago" for a report the extension sent; "" for Sleeper. */
export function freshnessText(report: ScoutingReport, now: number): string {
  const age = ageText(report.readAt, now);
  if (age === "") return "";
  if (report.lastSeason && report.readAt !== null) return lastSeasonLine(report.readAt);
  return `Sent by the extension from the ESPN league page (${age}). Open the league on ESPN again to refresh it.`;
}

export function seasonsText(report: ScoutingReport): string {
  const seasons = report.seasonsRead;
  if (seasons.length === 0) return "No past drafts to learn from yet";
  const noun = seasons.length === 1 ? "season" : "seasons";
  return `Read ${seasons.length} past ${noun} of this league (${seasons.join(", ")}).`;
}

/** By draft spot, then by name with "Team 2" before "Team 10". */
export function inDraftOrder(mates: readonly LeaguemateReport[]): readonly LeaguemateReport[] {
  return [...mates].sort(
    (a, b) =>
      (a.teamSlot ?? Infinity) - (b.teamSlot ?? Infinity) ||
      a.teamName.localeCompare(b.teamName, "en", { numeric: true }),
  );
}

/** What the server notes when the read of the past seasons failed (scouting/service.py). */
const NOT_READ = "Past seasons could not be read";

const readFailed = (report: ScoutingReport): boolean =>
  report.notes.some((note) => note.startsWith(NOT_READ));

const FAILED = "Past drafts couldn't be read just now";
const FAILED_HELP = "Open this page again in a few minutes to see each manager's habits.";

const UNUSED_WHY = { auction: "it was an auction", incomplete: "some of its picks are missing" };

/** A sentence for each past draft that was read and left out. */
export function unusedWords(report: ScoutingReport): readonly string[] {
  return report.unused.map(
    (u) => `We read the ${u.season} draft, but it can't be used: ${UNUSED_WHY[u.why]}.`,
  );
}

/** Why the page is empty, in one sentence; a read that failed is not a league without drafts. */
function emptyWords(report: ScoutingReport, platform: Platform): readonly [string, string] {
  if (readFailed(report)) return [FAILED, FAILED_HELP];
  if (report.unused.length > 0) {
    return ["No past drafts to learn from yet", unusedWords(report).join(" ")];
  }
  return [
    "No past drafts to learn from yet",
    platform === "espn"
      ? "Each manager's habits show here once this league has an earlier draft and you open the league on ESPN in Chrome with Handcuff on."
      : "Scouting needs one earlier draft of this league. After your first draft, each manager's habits show here.",
  ];
}

/** No leaguemate has a past draft here. With a forecast of round 1 the page opens on it and
 * says in one line where it comes from; without one: why it is empty and what to do. */
function NoPast(props: {
  readonly report: ScoutingReport;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly mySlot: number | null;
  readonly onChoose: () => void;
}): JSX.Element {
  const { report } = props;
  if (firstRound(report).length > 0) {
    const why = readFailed(report)
      ? `${FAILED}, so these come from how people usually draft. ${FAILED_HELP}`
      : report.unused.length > 0
        ? `${unusedWords(report).join(" ")} So these come from how people usually draft.`
        : "This league has no earlier draft, so these come from how people usually draft.";
    return <Board report={report} mySlot={props.mySlot} why={why} />;
  }
  const [title, why] = emptyWords(report, props.platform);
  return (
    <>
      <Empty
        heading={title}
        headingId="osc-empty-title"
        action={{
          label: props.platform === "yahoo" ? "Practice draft" : "Practice against this league",
          href: practiceHref(props.platform, props.leagueId),
        }}
        link={{ label: "Choose another league", onClick: props.onChoose }}
      >
        {why}
      </Empty>
      <Board report={report} mySlot={props.mySlot} bare />
    </>
  );
}

export function Report(props: {
  readonly report: ScoutingReport;
  readonly now?: number;
  readonly mySlot?: number | null;
}): JSX.Element {
  const { report } = props;
  const fresh = freshnessText(report, props.now ?? Date.now());
  return (
    <>
      <section class="ots-card osc-summary" data-plain="rule" aria-labelledby="osc-summary-title">
        <h2 id="osc-summary-title" class="osc-headline">
          {seasonsText(report)}
        </h2>
        {hintWords(report) !== null && <p class="otl-note">{hintWords(report)}</p>}
        {unusedWords(report).map((words) => (
          <p key={words} class="otl-note">
            {words}
          </p>
        ))}
        {fresh !== "" && <p class="otl-note">{fresh}</p>}
        <details class="osc-fold">
          <summary>How this works</summary>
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
      {report.season !== null &&
        report.season < new Date(props.now ?? Date.now()).getFullYear() && (
          <p class="otl-note">Numbered by last season's draft spots.</p>
        )}
      <Board report={report} mySlot={props.mySlot ?? null} />
    </>
  );
}

/** Whether a leaguemate's row has anything to say: a past draft or a predicted pick. */
const known = (mate: LeaguemateReport): boolean =>
  mate.seasons > 0 || mate.earlyPicks.length > 0 || firstPicksOf(mate).length > 0;

/** The seasons most leaguemates with a past draft have (the longer one when it is a tie),
 * or 0 when none has one. */
function usualSeasons(mates: readonly LeaguemateReport[]): number {
  const counts = new Map<number, number>();
  for (const { seasons } of mates) {
    if (seasons > 0) counts.set(seasons, (counts.get(seasons) ?? 0) + 1);
  }
  return [...counts].sort((a, b) => b[1] - a[1] || b[0] - a[0])[0]?.[0] ?? 0;
}

/** How far to trust habits from so little, said once for the page; null from three drafts
 * on. A row with fewer drafts than most says so itself. */
export function hintWords(report: ScoutingReport): string | null {
  const usual = usualSeasons(report.leaguemates);
  if (usual === 1) return "From 1 past draft, so take these as hints.";
  if (usual === 2) return "From 2 past drafts, so these are likely, not sure.";
  return null;
}

/** Round 1, then a row for each leaguemate that opens: two columns on a wide screen, read
 * down and then across, so an opened row grows in its own column. */
function Board(props: {
  readonly report: ScoutingReport;
  readonly mySlot: number | null;
  /** Where the forecast comes from, when not from this league's drafts. */
  readonly why?: string;
  /** The page has said that nobody has a past draft: only a row with a note says more. */
  readonly bare?: boolean;
}): JSX.Element {
  const { report } = props;
  const own = useContext(MatesContext);
  const everyone = inDraftOrder(report.leaguemates);
  const mates =
    props.bare === true
      ? everyone.filter((m) => known(m) || own?.notes?.has(m.managerId) === true)
      : everyone;
  const half = Math.ceil(mates.length / 2);
  const past = mates.some((m) => m.seasons > 0);
  const usual = usualSeasons(mates);
  return (
    <>
      {own !== null && (
        <Questions
          mates={own}
          teams={everyone.map((m) => ({ managerId: m.managerId, name: m.teamName }))}
        />
      )}
      <FirstRound report={report} why={props.why} />
      {mates.length > 0 && (own !== null || mates.some(known)) && (
        <div class="ots-card osc-mates">
          {[mates.slice(0, half), mates.slice(half)].map((column, c) => (
            <ul key={c} aria-label={c === 0 ? "Leaguemates" : "More leaguemates"}>
              {column.map((mate, i) => (
                <li key={mate.managerId}>
                  <Mate
                    mate={mate}
                    teams={report.teams}
                    past={past}
                    short={mate.seasons > 0 && mate.seasons < usual}
                    disc={mate.teamSlot ?? c * half + i + 1}
                    mine={props.mySlot !== null && mate.teamSlot === props.mySlot}
                  />
                </li>
              ))}
            </ul>
          ))}
        </div>
      )}
    </>
  );
}

/** He, as the player view shows him from this page: only how often he went there. */
function tapped(player: LikelyPick, pick: string): TapPlayer {
  return {
    ...player,
    team: player.nflTeam,
    facts: {
      tiles: [
        { name: `Goes at ${pick}`, value: shareText(player.probability), under: "of test drafts" },
      ],
      ways: [{ label: "See the Board", href: "/app/board/" }],
    },
  };
}

interface Spot {
  readonly team: string | null;
  readonly pick: EarlyPick;
  readonly player: LikelyPick;
  /** "1.03", or "3rd pick" while the draft order isn't set. */
  readonly at: string;
}

/** Each round 1 pick with a likeliest player, in order; none when there are fewer than two. */
function firstRound(report: ScoutingReport): readonly Spot[] {
  const unset = report.openPicks.length > 0;
  const picks = unset
    ? report.openPicks.map((pick) => ({ team: null, pick }))
    : report.leaguemates.flatMap((mate) =>
        mate.earlyPicks.map((pick) => ({ team: mate.teamName, pick })),
      );
  const spots = picks.flatMap(({ team, pick }) => {
    const player = pick.likely[0];
    if (pick.round !== 1 || player === undefined) return [];
    const at = unset ? `${ordinal(pick.pickNo)} pick` : pickLabel(pick, report.teams);
    return [{ team, pick, player, at }];
  });
  return spots.length < 2 ? [] : spots.sort((a, b) => a.pick.pickNo - b.pick.pickNo);
}

/** Round 1 as a draft board: at each pick, who picks and the likeliest player. */
function FirstRound(props: {
  readonly report: ScoutingReport;
  readonly why: string | undefined;
}): JSX.Element | null {
  const { report, why } = props;
  const unset = report.openPicks.length > 0;
  const spots = firstRound(report);
  if (spots.length === 0) return null;
  return (
    <section class="osc-first" aria-labelledby="osc-first-title">
      <h2 id="osc-first-title">Round 1, likeliest player at each pick</h2>
      {(why !== undefined || unset) && (
        <p class="osc-why">
          {why !== undefined && <span>{why} </span>}
          {unset && <span>Your draft order isn't set yet.</span>}
        </p>
      )}
      <ol style={{ "--across": spots.length % 6 === 0 ? 6 : spots.length % 4 === 0 ? 4 : 5 }}>
        {spots.map(({ team, pick, player, at }) => (
          <li key={pick.pickNo} class="ot-taps" style={{ "--team": teamWash(player.nflTeam) }}>
            <span class="osc-first-pick">
              <b>{at}</b> {team}
            </span>
            <Tap
              player={tapped(player, unset ? `the ${at}` : at)}
              pic={<PlayerPic source="sleeper" player={{ ...player, team: player.nflTeam }} />}
            />
            <span class="osc-first-name">
              {player.name}
              <small>{shareText(player.probability)}</small>
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** How many of three dots a confidence fills. */
const DOTS: Readonly<Record<string, number>> = { none: 0, low: 1, medium: 2, high: 3 };

interface RowProps {
  readonly mate: LeaguemateReport;
  /** Whether anyone here has a past draft: each row then says what is known of theirs. */
  readonly past: boolean;
  /** Fewer past drafts than most here: the row says how sure that is. */
  readonly short: boolean;
  /** The number the team's disc takes its color from. */
  readonly disc: number;
  readonly mine: boolean;
}

/** One leaguemate: a row that opens to habits and likely picks. The person's own is open. */
function Mate(props: RowProps & { readonly teams: number }): JSX.Element {
  const { mate } = props;
  const title = `osc-mate-${mate.managerId}`;
  const own = useContext(MatesContext);
  const writes = own !== null && !props.mine;
  if (!known(mate) && !writes) {
    return (
      <article class="osc-mate" aria-labelledby={title}>
        <div class="osc-row">
          <RowTop {...props} title={title} />
        </div>
        <Likeliest {...props} />
      </article>
    );
  }
  return (
    <article class="osc-mate" aria-labelledby={title}>
      <details open={props.mine}>
        <summary class="osc-row">
          <RowTop {...props} title={title} />
        </summary>
        <div class="osc-open">
          {mate.seasons > 0 && <Habits mate={mate} />}
          <FirstPicks mate={mate} />
          {mate.earlyPicks.length > 0 && <Early mate={mate} teams={props.teams} />}
          {writes && (
            <MateNote managerId={mate.managerId} name={mate.teamName} mates={own} title="h3" />
          )}
        </div>
      </details>
      <Likeliest {...props} />
    </article>
  );
}

/** A row's closed face: pick, disc, team, how they draft, the likeliest first pick. */
function RowTop(props: RowProps & { readonly title: string }): JSX.Element {
  const { mate, mine, past } = props;
  const first = mate.earlyPicks.find((pick) => pick.likely.length > 0)?.likely[0];
  return (
    <>
      {mate.teamSlot !== null && (
        <span class="osc-slot">
          <span class="ot-sr">Pick </span>
          {mate.teamSlot}
        </span>
      )}
      <TeamDisc team={props.disc} name={mate.teamName} mine={mine} size="s" plain />
      <span class="osc-who">
        <h2 id={props.title}>
          {mate.teamName}
          {mine && " (you)"}
        </h2>
        {!past && first !== undefined ? (
          <span class="osc-under">{first.name}</span>
        ) : (
          <span class="osc-under">
            {mate.seasons === 0 ? "No past drafts here" : shortHabits(mate.habits) || LIKE_REST}
          </span>
        )}
        {props.short && <Confidence mate={mate} />}
        {!mine && <OwnLine mate={mate} />}
      </span>
    </>
  );
}

/** What the person wrote, on a line of its own: it is said, not measured. */
function OwnLine({ mate }: { readonly mate: LeaguemateReport }): JSX.Element | null {
  const note = useContext(MatesContext)?.notes?.get(mate.managerId);
  if (note === undefined) return null;
  return <span class="osc-under osc-own">Your note: {saidWords(note)}</span>;
}

/** The likeliest first pick, at the row's end. Beside the summary and not inside it: his
 * picture is a button of its own. */
function Likeliest(props: {
  readonly mate: LeaguemateReport;
  readonly teams: number;
  readonly past: boolean;
}): JSX.Element | null {
  const early = props.mate.earlyPicks.find((pick) => pick.likely.length > 0);
  const first = early?.likely[0];
  if (early === undefined || first === undefined) return null;
  return (
    <span class="osc-top" title={likelyText(first)}>
      <Tap
        alone
        player={tapped(first, pickLabel(early, props.teams))}
        pic={<PlayerPic source="sleeper" player={{ ...first, team: first.nflTeam }} size="s" />}
      />
      {props.past && <span class="ot-sr">{first.name} </span>}
      <b>{shareText(first.probability)}</b>
    </span>
  );
}

const LIKE_REST = "Drafts like the rest";

function Confidence({ mate }: { readonly mate: LeaguemateReport }): JSX.Element {
  return (
    <span class="osc-under">
      <span class={`osc-dots osc-dots-${DOTS[mate.confidence] ?? 0}`} aria-hidden="true">
        <i />
        <i />
        <i />
      </span>
      {mate.confidenceText}
    </span>
  );
}

/** The habits that repeat from season to season, and the ones that don't. */
function Habits({ mate }: { readonly mate: LeaguemateReport }): JSX.Element {
  return (
    <div class="osc-past">
      {mate.habits.length > 0 ? (
        <ul class="osc-habits" aria-label={`${mate.teamName}: habits that repeat`}>
          {mate.habits.map((habit) => (
            <li key={habit.key}>{habit.text}</li>
          ))}
        </ul>
      ) : (
        <p class="osc-quiet">Nothing stands out from the league in their past drafts.</p>
      )}
      {mate.noPattern.length > 0 && (
        <details class="osc-quiet osc-nopattern">
          <summary>
            <span class="osc-tag">No pattern</span> {mate.noPattern.length} habit
            {mate.noPattern.length === 1 ? " doesn't" : "s don't"} repeat
          </summary>
          {mate.noPattern.join(", ")}: not shown, because it doesn't repeat from one season to the
          next.
        </details>
      )}
    </div>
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

/** The likeliest players at each of a team's early picks. */
function Early(props: { readonly mate: LeaguemateReport; readonly teams: number }): JSX.Element {
  const { mate, teams } = props;
  return (
    <div class="osc-early">
      <h3>Likely picks</h3>
      <p class="osc-quiet">How often each went there in our test drafts.</p>
      <ul class="osc-rounds">
        {mate.earlyPicks.map((pick) => (
          <li key={pick.pickNo}>
            <h4>{pickLabel(pick, teams)}</h4>
            {pick.likely.length === 0 ? (
              "—"
            ) : (
              <ul class="osc-likely" aria-label={`At ${pickLabel(pick, teams)}`}>
                {pick.likely.map((player) => (
                  <Likely key={player.name} player={player} at={pickLabel(pick, teams)} />
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Likely(props: { readonly player: LikelyPick; readonly at: string }): JSX.Element {
  const { player } = props;
  return (
    <li class="osc-lp ot-taps" title={likelyText(player)}>
      <Tap
        player={tapped(player, props.at)}
        pic={<PlayerPic source="sleeper" player={{ ...player, team: player.nflTeam }} size="s" />}
      />
      <span class="osc-lp-name">
        {player.name}{" "}
        <small>{[player.position, player.nflTeam].filter((p) => p !== null).join(" · ")}</small>
      </span>
      <span class="osc-lp-bar" aria-hidden="true">
        <i style={{ width: `${Math.round(player.probability * 100)}%` }} />
      </span>
      <b>{shareText(player.probability)}</b>
    </li>
  );
}
