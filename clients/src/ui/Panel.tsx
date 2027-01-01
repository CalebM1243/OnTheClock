/**
 * The Handcuff panel: one component for the in-page overlay and the dashboard.
 * It renders a `PanelView` and nothing else; all wording and numbers are decided in
 * `core/view.ts`.
 *
 * Names in it come from other people. Everything is rendered as text nodes (JSX
 * children), never as HTML. The one value from the server used as a URL is a
 * research finding's source link, and only after `safeLink` (core/format.ts) has
 * passed it as a plain http(s) address; the person sees its host name, and it opens
 * in a new tab with no referrer and no access back to this page.
 */
import { tabKey } from "../core/tab-key";
import { useLookPast, type Past } from "./FurtherDown";
import { LimitNote, LimitsContext } from "./LimitNote";
import { WaitContext, WaitLine, WaitTable } from "./WaitTable";
import { waitLine } from "../core/waiting";
import { InjuryTag } from "./InjuryTag";
import type { PicSize } from "./PlayerPic";
import { Star, StarContext, StarShape, TagBadge, TagsContext } from "./tags";
import { teamWash } from "./team-colors";
import { createContext, Fragment } from "preact";
import type { ComponentChildren, HTMLAttributes, JSX } from "preact";
import {
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "preact/hooks";

import { saysWait } from "../core/wait-time";
import type { Presence } from "../core/api.gen";
import { clockText, percent, points, signedPoints } from "../core/format";
import {
  NO_FINDER,
  find,
  isFinding,
  matching,
  positionsIn,
  type FinderState,
  type GoneHit,
} from "../core/finder";
import type { InjuryView } from "../core/injury";
import { listChance, mostAtRisk, myList, type MyList } from "../core/my-list";
import { isNarrowScreen } from "./narrow";
import { useNarrow } from "./strip";
import { goingBy, goingHead } from "../core/going";
import { shortName } from "../core/short-name";
import {
  DIAGNOSTICS_AFTER_SECONDS,
  GONE_BY_THEN,
  IF_GONE,
  NIGHT_WORDS,
  agoWords,
  pastRow,
  waitsUnderMore,
  waitsWhileWorking,
  leadPart,
  surname,
} from "../core/view";
import type {
  AdviceView,
  DynastyBanner,
  AuctionRow,
  AuctionView,
  BestPick,
  ByHandOffer,
  ClockView,
  FinderBoard,
  ConnectionView,
  FindingView,
  LandedView,
  NewsView,
  OddsRow,
  OddsView,
  OnBlockView,
  OptionRow,
  PlanView,
  PanelView,
} from "../core/view";
import { Empty, Logo, Notes, Waiting } from "./common";
import { WithAdvice } from "./mate-said";
import { NextPicksSlot } from "./next-picks-slot";
import { TurnNewsSlot } from "./turn-news-slot";
import { Pos } from "./words";
import { useBackCloses } from "./back-closes";
import { FindToggle, Finder } from "./Finder";
import { YourTeam } from "./YourTeam";
import { HighBid, Sold, TimeLeft } from "./AuctionFloor";
import { BlockCardRef, useBlockNow } from "./BlockNow";
import { Face, MySheet, TeamFooter, TeamPlayersContext, TeamRail, useTeamSheet } from "./MyTeam";
import { AdviceByesProvider, byeWords, useAdviceByes } from "./advice-byes";
import { TurnRail, useRails, type Rails } from "./Rails";
import { OpponentsTab } from "./Opponents";
import { ReportTab } from "./ReportTab";
import { PanelGuard } from "./PanelGuard";
import { PicksCredit } from "../site/PicksCredit";
import { BEAT, RISE, SETTLE, useArrive, useMove } from "./motion";

export { Logo };

export type TabId = "advice" | "odds" | "opponents" | "board" | "report";

/** The draft board, where the page has one (the website): its tab, and the line of the
 * latest picks under the clock. */
export interface PanelBoard {
  /** "Just taken: …"; "" before the first pick; null when no draft is under way. */
  readonly taken: string | null;
  /** "8 since your pick", beside the latest picks; "" when the room has made none while
   * the person waited (or the page can't tell). Left out: a page without that list. */
  readonly since?: string;
  /** The same latest picks drawn, in place of the words, which stay for a screen reader. */
  readonly strip?: JSX.Element | null;
  /** Seconds a team has for a pick, for the bar that empties along the clock's foot. */
  readonly pickSeconds?: number | null;
  /** A big monitor may show this board beside the advice (not an auction's, which has no
   * turns). */
  readonly wide?: boolean;
  readonly body: (view: BoardView, onView: (view: BoardView) => void) => JSX.Element;
}

/** How the Board tab is read: the picks since the person's own, or the whole grid. */
export type BoardView = "since" | "grid";

/** The colour set the person chose for the panel (none: the device decides). */
export type PanelTheme = "light" | "dark";

/** The person's word on who makes the picks of the team in `slot`. */
export type SayPresence = (slot: number, presence: Presence) => void;

export interface OtherDraftLine {
  readonly name: string;
  /** "is on now.", "starts in 12 min." */
  readonly when: string;
  readonly onSwitch: () => void;
}

export interface PanelProps {
  readonly view: PanelView;
  /** The website shows what waiting costs at each position (WaitTable.tsx). */
  readonly waitCosts?: boolean;
  /** Light or dark when the person chose one; left out, the panel follows the device. */
  readonly theme?: PanelTheme | undefined;
  readonly onChooseSlot: (slot: number) => void;
  /** The page is looking up which team is the person's: the picker says so, and waits. */
  readonly findingTeam?: boolean;
  /** Left out where there is no server to tell (still pictures): no control is shown. */
  readonly onSayPresence?: SayPresence;
  readonly onRetry: () => void;
  /** Put beside the clock (the "Tell me when I'm up" menu). */
  readonly clockExtra?: ComponentChildren;
  /** Drawn in the header, before the way out (the website's "Keep on top"). */
  readonly headExtra?: ComponentChildren;
  /** Copies the text for a bug report; true if it worked. Left out: no button. */
  readonly onCopyDiagnostics?: () => Promise<boolean>;
  readonly onCollapse?: () => void;
  readonly onOpenSettings?: () => void;
  /** Where "Go on by hand" leads, offered while the board is behind in a draft that can be
   * entered by hand. Left out: no button. */
  readonly onGoByHand?: (offer: ByHandOffer) => void;
  readonly board?: PanelBoard | undefined;
  readonly initialTab?: TabId;
  /** A filter already on (stills and tests); left out, the finder starts clear. */
  readonly initialFinder?: FinderState;
  /** The keeper page's address (the dashboard's own); left out, the keeper hint names
   * the page without a link. */
  readonly keepersPage?: string;
  /** The League page's address, for the way on from the draft report; left out (the
   * extension, a practice draft): no link. */
  readonly teamPage?: string;
  /** The panel has a whole page to itself: on a computer's width the person's team, and on
   * a wide one the teams picking before their turn, stay beside the advice. */
  readonly wholePage?: boolean;
  /** Stands under the advice, which scrolls above it. */
  readonly underAdvice?: ComponentChildren;
  /** The website's live draft: the way out is an arrow called "Your drafts" (in the
   * extension it opens the settings, and says so). */
  readonly ownPage?: boolean;
  /** Stands where "Handcuff" does, beside the logo. */
  readonly leagueName?: string;
  /** Another draft that is on or about to be: one line under the clock, hidden on the
   * person's own turn. */
  readonly other?: OtherDraftLine;
}

/** How many rows a list shows before "Show more". */
const FIRST_ROWS = 12;
const MORE_ROWS = 25;

/** The finder's state and what it needs of the board, handed to the tabs that have one. */
interface FinderCtx {
  readonly state: FinderState;
  readonly set: (state: FinderState) => void;
  readonly board: FinderBoard;
  /** The box is showing: asked for with Find, or something is being found. */
  readonly expanded: boolean;
  /** It was opened with a tap just now: the cursor goes into the box (once). */
  readonly focusNow: boolean;
  readonly toggle: () => void;
  /** The box tells whether it has the cursor. */
  readonly hasCursor: (has: boolean) => void;
  /** The box is in use where it always stands (the auction's): `toggle` closes it. */
  readonly open: () => void;
  /** Closes it, if open. */
  readonly close: () => void;
  /** "Who lasts" shows only the person's own list. */
  readonly mine: boolean;
  readonly setMine: (mine: boolean) => void;
  /** Opens "Who lasts" on the person's list, from another tab. */
  readonly openMine: () => void;
}

/** The id the advice tab's finder has, for its Find button to point at. */
const ADVICE_FINDER_ID = "otc-advice-finder";

export function chanceLevel(chance: number): "low" | "mid" | "high" {
  if (chance < 0.25) return "low";
  return chance < 0.6 ? "mid" : "high";
}

function Chance({ chance, label }: { readonly chance: number | null; readonly label: string }) {
  if (chance === null) {
    return (
      <span class="otc-dash">
        <span aria-hidden="true">–</span>
        <span class="otc-sr">{`${label}: unknown`}</span>
      </span>
    );
  }
  const width = `${Math.round(Math.min(1, Math.max(0, chance)) * 100)}%`;
  return (
    <span class="otc-chance" data-level={chanceLevel(chance)}>
      <span class="otc-sr">{`${label}: ${percent(chance)}`}</span>
      <b class="num" aria-hidden="true">
        {percent(chance)}
      </b>
      <span class="otc-bar" aria-hidden="true">
        <i style={{ width }} />
      </span>
    </span>
  );
}

/** On a phone at the person's turn "Could start at FLEX" says "Could start", and "3rd backup
 * WR" leaves out the position that stands before it: the rest would take a second line from
 * the next player. A screen reader hears it whole. */
function Long({ words }: { readonly words: string }): JSX.Element {
  const at = /^(.*\b(?:Could start|\d+(?:st|nd|rd|th) backup))( .+)$/.exec(words);
  if (at === null) return <>{words}</>;
  return (
    <>
      {at[1]}
      <span class="otc-role-rest">{at[2]}</span>
    </>
  );
}

/** Words with a shorter form for a narrow panel; the page's styles choose which is seen
 * (extension/room.styles.ts), and a screen reader always hears the full ones. */
function Fitted({ full, tight }: { readonly full: string; readonly tight: string }): JSX.Element {
  if (full === tight) return <>{full}</>;
  return (
    <>
      <span class="otc-full">
        <Long words={full} />
      </span>
      <span class="otc-tight" aria-hidden="true">
        {tight}
      </span>
    </>
  );
}

/** A player's team and role in as few words as say it: "KC · Starts" at his own position,
 * "LAC · FLEX" at another, "NYG · Bench", and the team alone with no role (a rookie draft).
 * "Could start" (a spot is still open for him) fits only alone; his picture has the team's logo. */
export function tightSub(team: string | null, role: string, position: string | null): string {
  if (role === "") return team ?? "";
  const starts = /^Starts(?: at (.+))?$/.exec(role);
  const slot = starts?.[1] === position ? undefined : starts?.[1];
  if (role.startsWith("Could start")) return "Could start";
  const short = starts ? (slot ?? "Starts") : "Bench";
  return team ? `${team} · ${short}` : short;
}

export function Player(props: {
  readonly name: string;
  readonly position: string | null;
  readonly sub?: string | null;
  /** `sub` said short, for a panel too narrow for it (beside ESPN's room). */
  readonly tight?: string;
  /** Shows the person's own tag on the player, if any (from the prep board). */
  readonly playerId?: string;
  readonly injury?: InjuryView | null;
  /** His NFL team's letters, for the logo and the color behind his picture. */
  readonly team?: string | null;
  readonly size?: PicSize;
  /** The tag stands on the line under the name, which then keeps its whole width (the
   * who-lasts table, where the star takes some of it). */
  readonly tagBelow?: boolean;
  /** The row, for the website's player view. */
  readonly of?: object;
  /** Already drafted: a league limit is no longer anything to say. */
  readonly gone?: boolean;
}) {
  const tag =
    props.playerId === undefined ? null : (
      <TagBadge playerId={props.playerId} starSays={props.tagBelow === true} />
    );
  return (
    <span class="otc-player">
      {props.playerId === undefined ? null : (
        <Face
          of={props.of}
          player={{
            playerId: props.playerId,
            name: props.name,
            position: props.position,
            team: props.team ?? null,
          }}
          size={props.size ?? "m"}
        />
      )}
      <span class="otc-player-text">
        <span class="otc-name-line">
          <span class="otc-player-name" title={props.name}>
            {props.name}
            {props.tagBelow === true ? null : tag}
          </span>
          <InjuryTag injury={props.injury} />
        </span>
        <span class="otc-player-sub" title={props.tight && (props.sub ?? "")}>
          <Pos position={props.position} />
          {props.sub ? (
            <>
              {" "}
              <Fitted full={props.sub} tight={props.tight ?? props.sub} />
            </>
          ) : null}
          {props.tagBelow === true ? tag : null}
        </span>
        {props.gone === true ? null : <LimitNote position={props.position} />}
      </span>
    </span>
  );
}

/** Which rows are up with `shown` asked for: all of them to there, less those that wait
 * while only the first screenful is. The first screenful stays up after "Show more". */
function upNow<T>(rows: readonly T[], shown: number, waits: (row: T) => boolean): T[] {
  const first = new Set(rows.filter((row) => !waits(row)).slice(0, FIRST_ROWS));
  return rows.filter((row, i) => first.has(row) || (shown > FIRST_ROWS && i < shown));
}

const noneWaits = (): boolean => false;

/** The rows to show now, and the "Show more" button. Pressing it moves focus to the first row
 * it added (the button may be gone once everything shows, and focus would be lost). */
function useShown<T>(
  rows: readonly T[],
  waits: (row: T) => boolean = noneWaits,
): [T[], JSX.Element | null] {
  const [shown, setShown] = useState(FIRST_ROWS);
  const added = useRef<{ list: Element | null; from: number } | null>(null);
  useEffect(() => {
    const wanted = added.current;
    if (wanted === null) return;
    added.current = null;
    const rows = wanted.list?.querySelectorAll<HTMLElement>(":scope > .otc-row, :scope > li");
    const first = rows?.[wanted.from];
    if (first === undefined) return;
    first.tabIndex = -1;
    first.focus();
  }, [shown]);
  const up = upNow(rows, shown, waits);
  const more =
    up.length < rows.length ? (
      <button
        type="button"
        class="otc-btn otc-more"
        onClick={(event) => {
          // Past what is up already, or one press could add nothing.
          const next = Math.max(shown, up.length) + MORE_ROWS;
          // Where the first row it adds will stand: held rows return between others.
          const from = upNow(rows, next, waits).findIndex((row) => !up.includes(row));
          added.current = { list: event.currentTarget.previousElementSibling, from };
          setShown(next);
        }}
      >
        Show more
      </button>
    ) : null;
  return [up, more];
}

/** An auction's money, where the snake draft has its seconds. */
function ClockMoney({ money }: { readonly money: ClockView["money"] }): JSX.Element | null {
  if (money === undefined) return null;
  return (
    <span class="otc-clock-money num">
      <b class="display">${money.left}</b>
      <span>
        left, {money.spots} {money.spots === 1 ? "spot" : "spots"}
      </span>
    </span>
  );
}

/** The headline and the line under it; `now` stands over both while it is there. */
function ClockText({
  clock,
  now,
}: {
  readonly clock: ClockView;
  readonly now: JSX.Element | null;
}) {
  const words = useMove<HTMLDivElement>(`${clock.headline}|${clock.sub ?? ""}`, RISE);
  return (
    <div class="otc-clock-text" ref={words} data-now={now === null ? undefined : ""}>
      <span class="otc-clock-head display" tabIndex={-1}>
        {clock.headline}
      </span>
      {clock.sub ? <span class="otc-clock-sub">{clock.sub}</span> : null}
      {now}
    </div>
  );
}

/** Set where the line under a waiting clock starts with words that need a second line. */
function longLine(sub: string): "true" | undefined {
  return sub.startsWith(NIGHT_WORDS) || saysWait(sub) ? "true" : undefined;
}

/** The share of the pick's time that is left, for the bar along the clock's foot. */
function timeLeft(left: number | null, of: number | null): { "--left": number } | undefined {
  if (left === null || of === null) return undefined;
  return { "--left": Math.min(1, left / of) };
}

function Clock(props: {
  readonly clock: ClockView;
  readonly behind: boolean;
  readonly extra?: ComponentChildren;
  /** Stands over the headline and last sale, which keep their room under it. */
  readonly now?: JSX.Element | null;
  readonly other?: OtherDraftLine | undefined;
  readonly pickSeconds: number | null;
}) {
  const { clock } = props;
  const low = clock.secondsLeft !== null && clock.secondsLeft <= 15;
  // The last seconds beat only on the person's own turn: someone else's are not their worry.
  const mine = clock.mode === "mine" && !props.behind;
  const last = mine && clock.secondsLeft !== null && clock.secondsLeft <= 10;
  const seconds = useMove<HTMLSpanElement>(clock.secondsLeft, last ? BEAT : null);
  return (
    <section
      class="otc-clock"
      data-mode={clock.mode}
      data-behind={String(props.behind)}
      data-won={clock.won === true ? "true" : undefined}
      data-long={longLine(clock.sub)}
      aria-label="Draft clock"
      style={timeLeft(clock.secondsLeft, props.pickSeconds)}
    >
      <ClockText clock={clock} now={props.now ?? null} />
      {clock.startSeconds === undefined ? null : (
        <span
          class="otc-clock-time display num"
          data-long={clock.startSeconds >= 3600 ? "true" : "false"}
          role="timer"
          aria-label={`Starts in ${clockText(clock.startSeconds)}`}
        >
          {clockText(clock.startSeconds)}
        </span>
      )}
      {clock.secondsLeft === null ? null : (
        <span
          class="otc-clock-time display num"
          ref={seconds}
          data-low={low ? "true" : "false"}
          data-long={clock.secondsLeft >= 3600 ? "true" : "false"}
          title="Estimated from when the last pick was seen"
          role="timer"
          aria-label={`About ${clock.secondsLeft} seconds left`}
        >
          {clockText(clock.secondsLeft)}
        </span>
      )}
      <ClockMoney money={clock.money} />
      {props.extra}
      <OtherDraft line={mine ? undefined : props.other} />
    </section>
  );
}

/** "Two QB Tuesdays starts in 12 min. Switch" */
function OtherDraft({ line }: { readonly line: OtherDraftLine | undefined }) {
  if (line === undefined) return null;
  return (
    <p class="otc-other">
      <span class="otc-other-name" dir="auto" title={line.name}>
        {line.name}
      </span>
      <span class="otc-other-when">{line.when}</span>
      <button type="button" class="otc-linkbtn" onClick={line.onSwitch}>
        Go to it
      </button>
    </p>
  );
}

function Findings({ findings }: { readonly findings: readonly FindingView[] }) {
  if (findings.length === 0) return null;
  return (
    <ul class="otc-findings" aria-label="Research">
      {findings.map((finding, index) => (
        <li key={`${finding.criterion}-${index}`}>
          <span class="otc-finding-head">
            <b>{finding.criterion}</b>
            {finding.effect ? <span class="num">{finding.effect}</span> : null}
            <span class="otc-finding-sure">{finding.confidence}</span>
          </span>
          <span class="otc-finding-text">{finding.summary}</span>
          {finding.links.length > 0 ? (
            <span class="otc-finding-links">
              {finding.links.map((link) => (
                <a
                  key={link.href}
                  href={link.href}
                  target="_blank"
                  rel="noopener noreferrer nofollow"
                  referrerpolicy="no-referrer"
                >
                  {link.host}
                </a>
              ))}
            </span>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

/** Fresh news a check found on a player between picks: a badge that opens to the
 * summary and the pages it rests on. It moved none of his numbers. */
function NewsBadge({ news }: { readonly news: NewsView | null }) {
  if (news === null) return null;
  return (
    <details class="otc-news" data-major={news.major ? "true" : "false"}>
      <summary>
        <span class="otc-news-badge">News: {news.label}</span>
      </summary>
      <span class="otc-news-text">{news.summary}</span>
      {news.links.length > 0 ? (
        <span class="otc-finding-links">
          {news.links.map((link) => (
            <a
              key={link.href}
              href={link.href}
              target="_blank"
              rel="noopener noreferrer nofollow"
              referrerpolicy="no-referrer"
            >
              {link.host}
            </a>
          ))}
        </span>
      ) : null}
      <span class="otc-news-note">Checked between picks; not in the numbers.</span>
    </details>
  );
}

/** An option's findings, folded away until asked for. The best pick's fold names
 * what the research looked at, so the list below it stays in view. */
function RowFindings({
  findings,
  named,
}: {
  readonly findings: readonly FindingView[];
  readonly named?: boolean;
}) {
  if (findings.length === 0) return null;
  return (
    <details class="otc-why" data-named={named ? "true" : "false"}>
      <summary>
        {named
          ? `Research: ${findings.map((finding) => finding.criterion).join(" · ")}`
          : `Research (${findings.length})`}
      </summary>
      <Findings findings={findings} />
    </details>
  );
}

/** The news about the players being chosen between, where the page has it. */
function TurnNews({ advice, mine }: { readonly advice: AdviceView; readonly mine: boolean }) {
  return useContext(TurnNewsSlot)?.(advice, mine) ?? null;
}

/** Between turns: the short list to work down, one row each, the likely one marked. */
function PlanCard(props: {
  readonly advice: AdviceView;
  readonly plan: PlanView;
  readonly finder: FinderCtx;
}) {
  const { advice, plan, finder } = props;
  const { week } = useAdviceByes();
  const label = advice.oddsLabel ?? "There at your pick";
  return (
    <section class="otc-card otc-plan" data-mine="false" aria-label={advice.title}>
      <div class="otc-card-top">
        <span class="otc-label">{advice.title}</span>
        <TurnNews advice={advice} mine={false} />
        <span class="otc-card-end">
          <span class="otc-card-role">{plan.heading}</span>
          <FindToggle
            expanded={finder.expanded}
            onToggle={finder.toggle}
            controls={ADVICE_FINDER_ID}
          />
        </span>
      </div>
      {plan.rows.length === 0 ? null : (
        <ol class="otc-plan-rows">
          {plan.rows.map((row, index) => (
            <li
              class="otc-plan-row"
              key={row.playerId}
              data-row
              data-likely={plan.likely === index ? "true" : "false"}
              data-apart={plan.apart === index ? "true" : "false"}
            >
              {plan.apart === index ? <span class="otc-plan-apart">{IF_GONE}</span> : null}
              <span class="otc-plan-who">
                <Player
                  of={row}
                  playerId={row.playerId}
                  size="s"
                  injury={row.injury}
                  name={row.name}
                  position={row.position}
                  team={row.nflTeam}
                  sub={[row.nflTeam, byeWords(week(row.nflTeam)), row.role]
                    .filter(Boolean)
                    .join(" · ")}
                  tight={tightSub(row.nflTeam, row.role, row.position)}
                />
                {row.dynastyLine === null ? null : (
                  <span class="otc-dynasty-line num">{row.dynastyLine}</span>
                )}
                <NewsBadge news={row.news} />
                <RowFindings findings={row.findings} />
              </span>
              <span class="otc-plan-odds">
                <Chance chance={row.chance} label={label} />
                {plan.likely === index ? (
                  <span class="otc-plan-flag">
                    <Fitted full="Likely still there" tight="Likely there" />
                  </span>
                ) : null}
              </span>
            </li>
          ))}
        </ol>
      )}
      {/* Under the rows, so that the line coming and going moves none of them. */}
      {advice.gone === null ? null : <p class="otc-gone">{advice.gone}</p>}
      {plan.note === null ? null : <p class="otc-plan-note">{plan.note}</p>}
      {plan.unlikely.length === 0 ? null : (
        <p class="otc-plan-note otc-plan-unlikely">
          {GONE_BY_THEN} {plan.unlikely.join(", ")}.
        </p>
      )}
    </section>
  );
}

function OptionRows(props: {
  readonly rows: readonly OptionRow[];
  readonly label: string | null;
  readonly title?: string | undefined;
  /** On the person's turn, where a phone has no room for a second line of headings. */
  readonly turn?: boolean;
  /** Rows that wait under "Show more" (the finder shows all it finds). */
  readonly waits?: (row: OptionRow) => boolean;
}) {
  const [up, more] = useShown(props.rows, props.waits);
  const { week } = useAdviceByes();
  if (props.rows.length === 0) return null;
  const label = props.label;
  return (
    <>
      <div
        class="otc-table"
        data-cols={label === null ? "options-plain" : "options"}
        role="table"
        aria-label={props.title ?? "Other options"}
        data-turn={props.turn === true ? "true" : "false"}
      >
        <div class="otc-row-head otc-label" role="row">
          <span role="columnheader">{props.title ?? "Other options"}</span>
          <span role="columnheader" class="otc-right">
            vs best
          </span>
          {label === null ? null : (
            <span role="columnheader">
              <span class="otc-head-full">{label}</span>
              <span class="otc-head-short" aria-hidden="true">
                Lasts
              </span>
            </span>
          )}
        </div>
        {up.map((row) => (
          <div class="otc-row" role="row" key={row.playerId}>
            <span role="cell">
              <Player
                of={row}
                playerId={row.playerId}
                injury={row.injury}
                name={row.name}
                position={row.position}
                team={row.nflTeam}
                sub={[row.nflTeam, byeWords(week(row.nflTeam)), row.role]
                  .filter(Boolean)
                  .join(" · ")}
                tight={tightSub(row.nflTeam, row.role, row.position)}
              />
              {row.dynastyLine === null ? null : (
                <span class="otc-dynasty-line num">{row.dynastyLine}</span>
              )}
              <NewsBadge news={row.news} />
              <RowFindings findings={row.findings} />
            </span>
            <span class="otc-behind otc-right num" role="cell">
              {row.behind === null ? "–" : signedPoints(-row.behind, MINUS)}
            </span>
            {label === null ? null : (
              <span role="cell">
                <Chance chance={row.chance} label={label} />
              </span>
            )}
          </div>
        ))}
      </div>
      {more}
      {up.some((row) => row.behind === null) && (
        <p class="otc-found-note">
          “–” means the player wasn’t compared closely, so no gap is given.
        </p>
      )}
    </>
  );
}

/** A player who will likely sell for more than the most to bid on him: let him go. */
export function letGo(row: AuctionRow): boolean {
  return row.price > row.bidUpTo;
}

/** The line under a player: his team, and why the most to bid isn't simply the price. */
function auctionSub(row: AuctionRow): string {
  const capped =
    row.bidUpTo < row.worth && !letGo(row) ? `worth $${row.worth}, more than you can bid` : null;
  const verdict = letGo(row)
    ? `let go: likely over $${row.bidUpTo}`
    : row.bargain
      ? "likely a bargain"
      : null;
  const range = row.priceRange === null ? null : `usually ${row.priceRange}`;
  return [row.nflTeam, verdict, capped, range].filter(Boolean).join(" · ");
}

/** The player up for bids has his own card, so the lists under it leave him out: whoever
 * was up last, until somebody else is. The word that bidding is over can come before the
 * sheet without him, and he must not come back for that moment. */
function useLastOnBlock(sheet: AuctionView): (rows: readonly AuctionRow[]) => AuctionRow[] {
  const last = useRef<string | null>(null);
  last.current = sheet.onBlock?.playerId ?? last.current;
  const id = last.current;
  return (rows) => rows.filter((row) => row.playerId !== id && row.playerId !== `sleeper:${id}`);
}

/** The "Worth to you" list, or what the finder kept of it (he is found by name). */
function AuctionFound(props: {
  readonly sheet: AuctionView;
  readonly finder: FinderCtx;
  readonly others: readonly AuctionRow[];
}) {
  const { sheet, finder, others } = props;
  if (!isFinding(finder.state)) return <AuctionRows rows={others} />;
  const found = find(finder.state, sheet.rows, [], finder.board.taken, (row) => row.playerId);
  return <AuctionSearched sheet={sheet} state={finder.state} found={found} />;
}

/** A shorter list than this holds every player the sheet has a value for. */
const LIST_IS_CUT_FROM = 25;

function AuctionSearched(props: {
  readonly sheet: AuctionView;
  readonly state: FinderState;
  readonly found: {
    readonly rows: readonly AuctionRow[];
    readonly gone: readonly GoneHit[];
    readonly none: boolean;
  };
}) {
  const { sheet, state, found } = props;
  const cut = sheet.rows.length >= LIST_IS_CUT_FROM;
  const version = sheet.rows.map((row) => `${row.playerId}:${row.bidUpTo}:${row.price}`).join();
  const past = useLookPast(state.query, version, cut && found.none);
  return (
    <>
      <AuctionRows rows={found.rows} />
      <GoneList hits={found.gone} />
      {past === null ? (
        <NoMatch found={found.none} state={state} />
      ) : (
        <FurtherDown past={past} state={state} sheet={sheet} />
      )}
    </>
  );
}

function FurtherDown(props: {
  readonly past: Past;
  readonly state: FinderState;
  readonly sheet: AuctionView;
}) {
  const { past, state } = props;
  const rows =
    past.kind === "found"
      ? past.rows
          .filter((option) => state.position === null || option.position === state.position)
          .map((option) => pastRow(props.sheet.injured, option))
      : [];
  if (rows.length > 0) {
    return (
      <>
        <p class="otc-found-note">Further down the sheet</p>
        <AuctionRows rows={rows} />
      </>
    );
  }
  const words = {
    cannot: `Not among the ${props.sheet.rows.length} players listed here.`,
    looking: "Looking…",
    failed: "Couldn't look past the first players. Try again.",
    found: noMatchText(state),
  }[past.kind];
  return (
    <p class="otc-found-note" role="status">
      {words}
    </p>
  );
}

function AuctionRows(props: { readonly rows: readonly AuctionRow[] }) {
  const [up, more] = useShown(props.rows);
  if (props.rows.length === 0) return null;
  return (
    <>
      <div class="otc-table" data-cols="auction" role="table" aria-label="Worth to you">
        <div class="otc-row-head otc-label" role="row">
          <span role="columnheader">Worth to you</span>
          <span role="columnheader" class="otc-right">
            Likely
          </span>
          <span role="columnheader" class="otc-right">
            Bid up to
          </span>
        </div>
        {up.map((row) => (
          <div
            class="otc-row"
            role="row"
            key={row.playerId}
            data-letgo={letGo(row) ? "true" : "false"}
          >
            <span role="cell">
              <Player
                of={row}
                playerId={row.playerId}
                name={row.name}
                position={row.position}
                injury={row.injury}
                team={row.nflTeam}
                sub={auctionSub(row)}
              />
              {row.dynastyLine === null ? null : (
                <span class="otc-dynasty-line num">{row.dynastyLine}</span>
              )}
            </span>
            <span class="otc-behind otc-right num" role="cell">
              ${row.price}
            </span>
            <span class="otc-money otc-right num" role="cell" data-bargain={String(row.bargain)}>
              ${row.bidUpTo}
            </span>
          </div>
        ))}
      </div>
      {more}
    </>
  );
}

/** Whom to put up, as rows like the list's: the likely price beside what he is worth. */
function Nominate(props: {
  readonly rows: readonly AuctionRow[];
  readonly putUp: readonly AuctionRow[];
  readonly words: string | null;
  /** Someone else can still bid more than the person can. */
  readonly outbid: boolean;
}) {
  if (props.rows.length === 0 && props.putUp.length === 0 && props.words !== null) {
    return (
      <section class="otc-nominate" aria-label="Players to nominate">
        <h3 class="display">Put up next</h3>
        <p>{props.words}</p>
      </section>
    );
  }
  // Nothing drains the others, short of money or not: put up a player you want.
  const drains = props.rows.length > 0;
  const rows = drains ? props.rows : props.putUp;
  if (rows.length === 0) return null;
  return (
    <section class="otc-nominate" aria-label="Players to nominate">
      <h3 class="display">Put up next</h3>
      <p>
        {drains
          ? "Others should pay more for them than they are worth to you."
          : `${props.outbid ? "Nobody left should cost the others much" : "The others are short of money"}, so put up the player you want most.`}
      </p>
      <div class="otc-table" data-cols="auction" role="table" aria-label="Put up next">
        <div class="otc-row-head otc-label" role="row">
          <span role="columnheader">Player</span>
          <span role="columnheader" class="otc-right">
            Likely
          </span>
          <span role="columnheader" class="otc-right">
            Worth
          </span>
        </div>
        {rows.map((row) => (
          <div class="otc-row" role="row" key={row.playerId}>
            <span role="cell">
              <Player
                of={row}
                playerId={row.playerId}
                name={row.name}
                position={row.position}
                injury={row.injury}
                team={row.nflTeam}
                sub={[row.nflTeam, !drains && letGo(row) ? "likely over your bid" : null]
                  .filter(Boolean)
                  .join(" · ")}
              />
            </span>
            <span class="otc-money otc-right num" role="cell">
              ${row.price}
            </span>
            <span class="otc-behind otc-right num" role="cell">
              ${row.worth}
            </span>
          </div>
        ))}
      </div>
    </section>
  );
}

/** His picture; where the page has a player view, a tap on it opens him. */
function BlockPicture(props: { readonly block: OnBlockView; readonly name: string }): JSX.Element {
  const { block, name } = props;
  const tap = useContext(TeamPlayersContext)?.block;
  if (tap !== undefined) return tap(block, name);
  const { playerId, position, nflTeam } = block;
  return <Face player={{ playerId, name, position, team: nflTeam }} size="l" />;
}

/** The player up for bids, first: the moment the advice matters most. */
function OnBlock({ block }: { readonly block: OnBlockView }) {
  const low = block.secondsLeft !== null && block.secondsLeft <= 10;
  const verdict = useMove<HTMLElement>(`${block.playerId}|${block.headline}`, RISE);
  return (
    <section
      class="otc-card otc-card-lead otc-block ot-taps"
      aria-label="On the block"
      data-verdict={block.verdict}
      style={{ "--pick": teamWash(block.nflTeam) }}
    >
      <div class="otc-card-top" ref={useContext(BlockCardRef)}>
        <span class="otc-label">On the block</span>
        {block.secondsLeft === null ? null : (
          <span
            class="otc-card-role num"
            data-low={String(low)}
            role="timer"
            aria-label={`About ${block.secondsLeft} seconds left`}
          >
            {clockText(block.secondsLeft)} left
          </span>
        )}
      </div>
      <TimeLeft key={block.playerId} seconds={block.secondsLeft} />
      <div class="otc-best otc-lead">
        <div class="otc-lead-who">
          {block.name === null ? null : <BlockPicture block={block} name={block.name} />}
          <div class="otc-best-main">
            <span class="otc-name-line">
              <span class="otc-best-name display">{block.name ?? block.stranger}</span>
              <InjuryTag key={block.playerId} injury={block.injury} />
            </span>
            <span class="otc-best-meta num">
              {/* A player with no row yet keeps the line's height, so the card doesn't jump. */}
              {block.position === null ? "\u00a0" : <Pos position={block.position} />}{" "}
              {block.nflTeam}
            </span>
            <HighBid block={block} />
            <LimitNote position={block.position} />
          </div>
        </div>
        <div class="otc-block-verdict">
          <b class="display num" ref={verdict}>
            {block.headline}
          </b>
          <span>{block.detail}</span>
        </div>
      </div>
    </section>
  );
}

/** How many of the players found are brought into sight. */
const FOUND_IN_SIGHT = 3;

/** On a phone the finder's box stands below the player on the block (#1572) or the best
 * pick, off the screen or with the keyboard over what it finds.
 * The box must stay where it is in the page (moving a box that has the cursor puts an
 * iPhone's keyboard away), so while it is in use the panel is scrolled to it: the box and
 * what it found are then first under the tabs, and the header says who is being sold.
 * Again when the player on the block changes; back to the top of the tab once closed. */
function useBoxOnTop(open: boolean, block: string | null, finding: boolean) {
  const list = useRef<HTMLDivElement>(null);
  const was = useRef(false);
  useEffect(() => {
    const part = open ? list.current?.querySelector(".otc-finder") : was.current && list.current;
    was.current = open;
    if (part && isNarrowScreen()) part.scrollIntoView?.();
  }, [open, block]);
  // Elsewhere the box stays put, but what it found may lie below a laptop's window: a few
  // rows are brought up, and never so far that the box itself leaves.
  useEffect(() => {
    if (!finding || isNarrowScreen()) return;
    const rows = [...(list.current?.querySelectorAll(".otc-table .otc-row") ?? [])];
    const last = rows.slice(0, FOUND_IN_SIGHT).at(-1);
    for (const part of [last, list.current?.querySelector(".otc-finder")]) {
      part?.scrollIntoView?.({ block: "nearest" });
    }
  }, [finding]);
  return list;
}

/** The finder of the auction's list, which is always there: using it opens it. On a phone
 * it is closed with its button, elsewhere by leaving it empty. */
function AuctionFinder({ sheet, finder }: { sheet: AuctionView; finder: FinderCtx }) {
  const phone = isNarrowScreen();
  return (
    <Finder
      state={finder.state}
      onChange={finder.set}
      positions={positionsIn(sheet.rows)}
      what="the auction list"
      onFocusChange={(has) => {
        finder.hasCursor(has);
        if (has) finder.open();
        else if (!phone && !isFinding(finder.state)) finder.close();
      }}
      onClose={finder.expanded && phone ? finder.toggle : undefined}
    />
  );
}

function AuctionSheet(props: {
  readonly sheet: AuctionView;
  readonly notes: readonly string[];
  readonly finder: FinderCtx;
}) {
  const { sheet, finder } = props;
  const updating = useContext(UnderCard);
  const nominate = (
    <Nominate
      rows={sheet.nominate}
      putUp={sheet.putUp}
      words={sheet.putUpWords}
      outbid={(sheet.othersMaxBid ?? 0) > sheet.maxBid}
    />
  );
  const list = useBoxOnTop(
    finder.expanded,
    sheet.onBlock?.playerId ?? null,
    isFinding(finder.state),
  );
  const theirs =
    sheet.othersMaxBid === null ? null : `Anyone else can bid up to $${sheet.othersMaxBid}.`;
  const others = [theirs, sheet.heat].filter(Boolean).join(" ");
  const listed = useLastOnBlock(sheet);
  const nominate = (
    <Nominate rows={listed(sheet.nominate)} putUp={listed(sheet.putUp)} words={sheet.putUpWords} />
  );
  return (
    <div class="otc-fade" ref={list} data-open={finder.expanded || undefined}>
      {sheet.onBlock === null ? null : <OnBlock block={sheet.onBlock} />}
      <Sold
        sale={sheet.sold ?? null}
        waiting={sheet.onBlock === null && !sheet.nominateFirst}
        up={sheet.onBlock !== null}
      />
      {sheet.onBlock === null ? null : updating}
      {sheet.nominateFirst ? nominate : null}
      {sheet.onBlock === null ? updating : null}
      <section class="otc-card otc-money-card" aria-label="Your budget">
        <p class="otc-most">
          <b class="display num">${sheet.maxBid}</b> <span>most you can bid on one player</span>
        </p>
        {others === "" ? null : <p class="otc-heat num">{others}</p>}
      </section>
      <AuctionFinder sheet={sheet} finder={finder} />
      <AuctionFound sheet={sheet} finder={finder} others={listed(sheet.rows)} />
      {sheet.nominateFirst ? null : nominate}
      <Notes notes={props.notes} />
    </div>
  );
}

/** A true minus sign: a hyphen sits too low and too short beside figures. */
const MINUS = "\u2212";

function FillDefenders(props: { readonly text: string | null; readonly lead?: boolean }) {
  const { text } = props;
  if (text === null) return null;
  return (
    <section
      class="otc-dynasty otc-fill"
      data-lead={props.lead === true ? "true" : "false"}
      aria-label="Defenders"
    >
      <span class="otc-dynasty-title">{text}</span>
    </section>
  );
}

/** Which dynasty draft this is, and, until the numbers are calibrated, that they
 * are a first estimate. */
function Dynasty({ banner }: { readonly banner: DynastyBanner | null }) {
  if (banner === null) return null;
  return (
    <section class="otc-dynasty" aria-label="Dynasty draft">
      <span class="otc-dynasty-title">{banner.title}</span>
      {banner.note === null ? null : <span class="otc-dynasty-note">{banner.note}</span>}
    </section>
  );
}

/** How long a name must have been on the screen for its going to be worth saying, and
 * how long it is then said (ms). */
export const SEEN_MS = 1000;
export const SAID_MS = 5000;

/** The first player on the card a moment ago, when the answer for this pick settles on
 * another one and the earlier one was on the screen long enough to be read. What the card
 * drew is what counts, so an unfinished answer is included; a player since taken is not. */
function useWas(
  turn: string | null,
  best: BestPick,
  settled: boolean,
  taken: ReadonlySet<string>,
): string | null {
  const [was, setWas] = useState<string | null>(null);
  const seen = useRef<{
    turn: string;
    id: string;
    name: string;
    since: number;
    /** The last other player who was up long enough to be read. */
    read: { id: string; name: string } | null;
  } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  useEffect(() => {
    const now = Date.now();
    let card = seen.current;
    if (turn === null || card === null || card.turn !== turn) {
      clearTimeout(timer.current);
      setWas(null);
      card = turn === null ? null : { ...shownNow(best), turn, since: now, read: null };
      seen.current = card;
      return;
    }
    if (card.id !== best.playerId) {
      if (now - card.since >= SEEN_MS) card.read = { id: card.id, name: card.name };
      Object.assign(card, shownNow(best), { since: now });
      // What was said about an earlier change is not true of this one.
      clearTimeout(timer.current);
      setWas(null);
    }
    const read = card.read;
    if (!settled || read === null) return;
    card.read = null;
    // Nor one still level with this one: the change between them means nothing.
    if (read.id === best.playerId || taken.has(read.id) || best.level.includes(read.id)) return;
    setWas(read.name);
    timer.current = setTimeout(() => setWas(null), SAID_MS);
  }, [turn, best.playerId, settled]);
  return was;
}

const shownNow = (best: BestPick) => ({ id: best.playerId, name: best.name });

/** Whether the person has opened the longer reasons: kept for as long as the panel is. */
const ReasonsOpen = createContext<readonly [boolean, () => void]>([false, () => {}]);

/** A reason; one about lasting can be cut back to its opening (see `fitReasons`). */
function Reason({ text }: { readonly text: string }): JSX.Element {
  const lead = leadPart(text);
  if (lead === null) return <span>{text}</span>;
  return (
    <span>
      {lead}
      <span class="otc-reason-rest">{text.slice(lead.length)}</span>
      <span class="otc-reason-stop" aria-hidden="true">
        .
      </span>
    </span>
  );
}

/** Where the reasons keep to two lines (the closed card on the person's turn), shows none
 * of them in part: one that would wrap is marked, and the styles show the first one's
 * opening alone and keep a later one back for "Why". True when any was. */
function fitReasons(list: HTMLUListElement): boolean {
  // The closed card's styles are the ones that let a reason move to a second, unseen column.
  const closed = getComputedStyle(list).flexWrap === "wrap";
  for (const item of list.children) {
    item.removeAttribute("data-lead");
    if (closed && item.scrollHeight > 1.5 * parseFloat(getComputedStyle(item).lineHeight)) {
      item.setAttribute("data-lead", "");
    }
  }
  return list.querySelector("[data-lead]") !== null;
}

/** The card's reasons. On a phone, on the person's turn, they keep to two lines and the
 * research is put away (see the styles); "Why" opens the rest. `more`: there is research. */
function Reasons(props: {
  readonly reasons: readonly string[];
  readonly more: boolean;
  /** All of them show from the start, with no "Why". */
  readonly all?: boolean;
}): JSX.Element {
  const [asked, setOpen] = useContext(ReasonsOpen);
  const open = asked || props.all === true;
  const narrow = useNarrow();
  const list = useRef<HTMLUListElement>(null);
  const [cut, setCut] = useState(false);
  useLayoutEffect(() => {
    const element = list.current;
    if (element === null) return;
    const short = fitReasons(element);
    if (open) return;
    const research = element.closest(".otc-card")?.querySelector(".otc-why");
    setCut(
      short ||
        element.scrollHeight > element.clientHeight + 1 ||
        // A reason that doesn't fit whole stands in a second column, out of sight.
        element.scrollWidth > element.clientWidth + 1 ||
        (!!research && getComputedStyle(research).display === "none"),
    );
  });
  // The button goes when pressed: the keyboard's place moves to what it opened.
  const openUp = (): void => {
    setOpen();
    list.current?.focus({ preventScroll: true });
  };
  return (
    <div class="otc-reasons-row" data-open={open ? "true" : "false"}>
      <ul class="otc-reasons" ref={list} tabIndex={-1}>
        {props.reasons.map((reason) => (
          <li key={reason}>
            <Reason text={reason} />
          </li>
        ))}
      </ul>
      {(cut || (props.more && narrow)) && !open ? (
        <button type="button" class="otc-reasons-why" onClick={openUp}>
          Why
        </button>
      ) : null}
    </div>
  );
}

/** The player just drafted, in the lead card's place until the next plan is ready. */
function LandedCard(props: {
  readonly landed: LandedView;
  readonly lost: boolean;
  readonly onReport: (() => void) | null;
}): JSX.Element {
  const { landed } = props;
  const arrived = useArrive<HTMLDivElement>(SETTLE);
  return (
    <section
      class="otc-card otc-card-lead otc-landed"
      data-mine="false"
      aria-label="You drafted"
      style={{ "--pick": teamWash(landed.nflTeam) }}
    >
      <div class="otc-card-top">
        <span class="otc-label">You drafted</span>
      </div>
      <div class="otc-best otc-lead" ref={arrived}>
        <div class="otc-lead-who">
          <Face
            player={{
              playerId: landed.playerId,
              name: landed.name,
              position: landed.position,
              team: landed.nflTeam,
            }}
            size="l"
          />
          <div class="otc-best-main">
            <span class="otc-best-name display">{landed.name}</span>
            <span class="otc-best-meta num">
              <Pos position={landed.position} /> {landed.nflTeam}
            </span>
          </div>
        </div>
        <div class="otc-lead-band">
          <div class="otc-best-value">
            <b class="display num">{landed.pick}</b>
            <span>{landed.overall}</span>
          </div>
          {landed.role === null ? null : <span class="otc-card-role">{landed.role}</span>}
        </div>
      </div>
      <p class="otc-landed-next" aria-hidden="true">
        {landed.next === null
          ? "That was your last pick."
          : props.lost
            ? `Your next pick is ${landed.next}.`
            : `Planning your next pick, ${landed.next}…`}
      </p>
      {props.onReport === null ? null : (
        <button type="button" class="otc-btn" onClick={props.onReport}>
          See your draft report
        </button>
      )}
    </section>
  );
}

/** The most players a toss-up draws; any more are counted. */
const TILES = 3;

/** The players of a toss-up, the one on the card first; null where the card draws its
 * ordinary band. While a pick is still being worked out, the level players it has so far
 * hold the room (unseen), so the card doesn't jump when the answer comes. */
function levelRows(advice: AdviceView, best: BestPick): readonly OptionRow[] | null {
  const waiting = advice.pending !== null && best.band === null && best.level.length > 0;
  if (best.band?.kind !== "toss" && !waiting) return null;
  const rows = [best.playerId, ...best.level].flatMap(
    (id) => advice.listed.find((row) => row.playerId === id) ?? [],
  );
  return rows.length > 1 ? rows : null;
}

function LevelTile(props: {
  readonly row: OptionRow;
  readonly onCard: boolean;
  readonly odds: string | null;
}) {
  const { row, odds } = props;
  const bye = byeWords(useAdviceByes().week(row.nflTeam));
  const chance = odds === null || row.chance === null ? null : row.chance;
  // "There at 9.08" reads "10% at 9.08" beside the figure.
  const when = odds?.replace(/^There /, "") ?? "";
  const said = [
    row.name,
    props.onCard ? "on the card" : null,
    row.position,
    row.nflTeam,
    bye,
    chance === null ? null : `${odds}: ${percent(chance)}`,
  ];
  return (
    <li class="otc-level-tile" data-on={props.onCard ? "true" : undefined}>
      <Face
        of={row}
        player={{
          playerId: row.playerId,
          name: row.name,
          position: row.position,
          team: row.nflTeam,
        }}
        size="s"
      />
      <span class="otc-sr">{said.filter(Boolean).join(", ")}</span>
      <b class="otc-level-name" aria-hidden="true">
        {surname(row.name, row.position)}
      </b>
      <span class="otc-level-meta num" aria-hidden="true">
        {/* The bye goes to the next line whole, in a tile too narrow for it. */}
        <Pos position={row.position} />{" "}
        {[row.nflTeam, bye?.replace(" ", "\u00a0")].filter(Boolean).join(" · ")}
      </span>
      {chance === null ? null : (
        <span class="otc-level-odds num" data-level={chanceLevel(chance)} aria-hidden="true">
          <b>{percent(chance)}</b> {when}
        </span>
      )}
    </li>
  );
}

/** A toss-up, drawn: the level players side by side, each with his chance to last. */
function Level(props: {
  readonly rows: readonly OptionRow[];
  readonly best: BestPick;
  readonly odds: string | null;
}) {
  const { rows, best } = props;
  const shown = rows.slice(0, TILES);
  const names = rows.map((row) => row.name);
  const all = `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
  return (
    <div class="otc-level" data-wait={best.band?.kind === "toss" ? undefined : "true"}>
      <div class="otc-level-head">
        <b class="display" aria-hidden="true">
          Toss-up
        </b>
        <span class="otc-sr">{`Toss-up: ${all}.`}</span>
        {rows.length > TILES ? <span class="otc-level-more">+{rows.length - TILES}</span> : null}
        <span class="otc-card-role">{best.role}</span>
      </div>
      <ul class="otc-level-tiles">
        {shown.map((row) => (
          <LevelTile
            key={row.playerId}
            row={row}
            onCard={row.playerId === best.playerId}
            odds={props.odds}
          />
        ))}
      </ul>
    </div>
  );
}

/** Who the card is about and what they add: the name (a size smaller, "so far" beside it,
 * while the answer is unfinished) and the big number. */
function LeadPick(props: {
  readonly best: BestPick;
  readonly working: boolean;
  readonly level: readonly OptionRow[] | null;
  readonly odds: string | null;
}) {
  const { best, working, level } = props;
  const byes = useAdviceByes();
  return (
    <>
      <div class="otc-lead-who">
        <Face
          of={best}
          player={{
            playerId: best.playerId,
            name: best.name,
            position: best.position,
            team: best.nflTeam,
          }}
          size="l"
        />
        <div class="otc-best-main">
          <span class="otc-name-line">
            <span class="otc-best-name display">
              {best.name} <TagBadge playerId={best.playerId} />
            </span>
            {working ? <span class="otc-sofar">so far</span> : null}
            <InjuryTag key={best.playerId} injury={best.injury} />
          </span>
          <span class="otc-best-meta num">
            <Pos position={best.position} />{" "}
            {[
              best.nflTeam,
              byeWords(byes.week(best.nflTeam)),
              `${points(best.projectedPoints)} projected points`,
            ]
              .filter(Boolean)
              .join(" · ")}
          </span>
          <SameBye names={byes.sameWeek(best)} />
          {best.dynastyLine === null ? null : (
            <span class="otc-dynasty-line num">{best.dynastyLine}</span>
          )}
          <LimitNote position={best.position} />
          <NewsBadge news={best.news} />
        </div>
      </div>
      {level === null ? <Band best={best} /> : <Level rows={level} best={best} odds={props.odds} />}
    </>
  );
}

/** One quiet line, on the best pick only: it changes no order and no number. */
function SameBye({ names }: { readonly names: readonly string[] }): JSX.Element | null {
  if (names.length === 0) return null;
  return <span class="otc-best-meta">Same bye as {names.join(" and ")}</span>;
}

function Band({ best }: { readonly best: BestPick }): JSX.Element {
  return (
    <div class="otc-lead-band" data-band={best.band?.kind ?? "role"}>
      {best.band === null ? null : (
        <div class="otc-best-value">
          <b class="display num">{best.band.big}</b>
          <span>{best.band.words}</span>
          {best.band.small === null ? null : <small>{best.band.small}</small>}
        </div>
      )}
      <span class="otc-card-role">{best.role}</span>
    </div>
  );
}

/** The reasons, under "Why a kicker now" or "The kicker can wait" on a turn that needs saying. */
function CardReasons(props: {
  readonly best: BestPick;
  readonly mine: boolean;
  /** On a phone, more waits behind "Why": whom the person would get next, or what falls
   * off most. */
  readonly moreWaits: boolean;
}): JSX.Element | null {
  const { best } = props;
  const more = props.mine && (best.findings.length > 0 || props.moreWaits);
  const early = best.early ?? null;
  return (
    <>
      {early === null ? null : <p class="otc-early">{early}</p>}
      {best.reasons.length === 0 && !more ? null : (
        // In a toss-up the players beside him need the room: the rest waits behind "Why".
        <Reasons
          reasons={best.reasons}
          more={more}
          all={early !== null && best.band?.kind !== "toss"}
        />
      )}
    </>
  );
}

/** Whom the person would probably get next: at once in a toss-up, where it helps to
 * choose, and on a phone behind "Why" for a clear best pick. */
function WhoNext({ advice }: { readonly advice: AdviceView }): JSX.Element | null {
  const Next = useContext(NextPicksSlot);
  const [asked] = useContext(ReasonsOpen);
  const narrow = useNarrow();
  const { next } = advice;
  if (Next === null) return null;
  // While a toss-up is being worked out its sentence's line is held, so the list stays put.
  const held = advice.pending !== null && (advice.best?.level.length ?? 0) > 0;
  if (next === undefined) return held ? <div class="otc-next-held" aria-hidden="true" /> : null;
  const all = asked || (advice.best?.early ?? null) !== null;
  return next.rows.length > 1 || all || !narrow ? <Next next={next} /> : null;
}

/** The card's title; while the pick is being worked out it has a shorter form. */
function CardTitle({ title, working }: { readonly title: string; readonly working: boolean }) {
  return working ? <Fitted full={title} tight="Finding your pick…" /> : <>{title}</>;
}

/** Whether the best-pick card is lit: a final answer on the person's turn, unless the
 * defender card leads. */
function lit(advice: AdviceView, mine: boolean): "true" | "false" {
  const final = advice.fresh && !advice.checking;
  const settled = final || advice.pending === "soFar";
  return mine && settled && !advice.connectionLost && !advice.defendersLead ? "true" : "false";
}

/** Whether the line about the position that falls off most waits behind "Why", as the
 * other reasons past the first do on a phone. */
function useFall(mine: boolean): { readonly behindWhy: boolean } {
  const odds = useContext(WaitContext);
  const [asked] = useContext(ReasonsOpen);
  const narrow = useNarrow();
  const said = mine && odds !== null && waitLine(odds) !== null;
  return { behindWhy: said && !asked && narrow };
}

/** The best-pick card (never moved or changed by the finder). */
function BestCard(props: {
  readonly advice: AdviceView;
  readonly mine: boolean;
  readonly finder: FinderCtx;
}) {
  const { advice, mine, finder } = props;
  const best = advice.best as BestPick;
  const working = advice.pending === "working";
  // The name comes to full size with the card's own movement: that is "this is it".
  const lead = useMove<HTMLDivElement>(working ? "working" : best.playerId, working ? null : RISE);
  // The connection lost, or an earlier board once the pick is over, settles nothing.
  const settled = !working && !advice.connectionLost;
  const was = useWas(advice.turn, best, settled, finder.board.takenIds);
  const nextWaits = useContext(NextPicksSlot) !== null && advice.next?.rows.length === 1;
  const fall = useFall(mine);
  return (
    <section
      class="otc-card otc-card-lead"
      data-mine={lit(advice, mine)}
      data-turn={mine ? "true" : "false"}
      data-working={working ? "true" : "false"}
      data-was={was === null ? "false" : "true"}
      aria-label={advice.title}
      aria-busy={working}
      style={{ "--pick": teamWash(best.nflTeam) }}
    >
      <div class="otc-card-top">
        <span class="otc-label">
          <CardTitle title={advice.title} working={working} />
        </span>
        <TurnNews advice={advice} mine={mine} />
        <span class="otc-card-end">
          <FindToggle
            expanded={finder.expanded}
            onToggle={finder.toggle}
            controls={ADVICE_FINDER_ID}
          />
        </span>
      </div>
      <div class="otc-best otc-lead" ref={lead}>
        <LeadPick
          best={best}
          working={working}
          level={levelRows(advice, best)}
          odds={advice.oddsLabel}
        />
      </div>
      {best.tossUp === null || best.band?.kind === "toss" ? null : (
        <p class="otc-tossup">{best.tossUp}</p>
      )}
      <CardReasons best={best} mine={mine} moreWaits={nextWaits || fall.behindWhy} />
      {fall.behindWhy ? null : <WaitLine mine={mine} />}
      {was === null ? null : <p class="otc-was">Was {was} a moment ago.</p>}
      <WhoNext advice={advice} />
      <RowFindings findings={best.findings} named />
    </section>
  );
}

function AdviceTab(props: Parameters<typeof AdviceList>[0]) {
  const { advice } = props;
  if (advice.landed === null) return <AdviceList {...props} />;
  return (
    <div class="otc-fade">
      <LandedCard landed={advice.landed} lost={advice.connectionLost} onReport={props.onReport} />
      <Notes notes={advice.notes} />
    </div>
  );
}

function NoAdvice(props: { readonly advice: AdviceView }): JSX.Element {
  const { status, reason } = props.advice;
  return status === "pending" ? <Waiting>{reason}</Waiting> : <Empty>{reason}</Empty>;
}

/** The options after the card or the plan, without the players the card's toss-up draws
 * (those it only counts stay). The ranks are unchanged. */
function OtherOptions({ advice, mine }: { readonly advice: AdviceView; readonly mine: boolean }) {
  const { plan, best } = advice;
  const tossUp = plan === null && best?.band?.kind === "toss" ? levelRows(advice, best) : null;
  const drawn = new Set(tossUp?.slice(0, TILES).map((row) => row.playerId));
  return (
    <OptionRows
      rows={advice.others.filter((row) => !drawn.has(row.playerId))}
      label={advice.oddsLabel}
      title={plan === null ? undefined : plan.afterLabel}
      turn={mine && plan === null}
      waits={advice.pending === "working" ? waitsWhileWorking : waitsUnderMore}
    />
  );
}

/** The box that searches the options. */
function AdviceFinder({
  advice,
  finder,
}: {
  readonly advice: AdviceView;
  readonly finder: FinderCtx;
}) {
  return (
    <Finder
      id={ADVICE_FINDER_ID}
      state={finder.state}
      onChange={finder.set}
      positions={positionsIn(advice.listed)}
      what="the options"
      focusOnOpen={finder.focusNow}
      onFocusChange={finder.hasCursor}
      onClose={isNarrowScreen() ? finder.toggle : undefined}
    />
  );
}

function AdviceList(props: {
  readonly advice: AdviceView;
  readonly mine: boolean;
  readonly odds: OddsView;
  readonly finder: FinderCtx;
  /** Opens the report tab, once there is one. */
  readonly onReport: (() => void) | null;
}) {
  const { advice, mine, finder } = props;
  if (advice.status === "ready" && advice.auction !== null) {
    return (
      <>
        <FillDefenders text={advice.fillDefenders} />
        <Dynasty banner={advice.dynasty} />
        <AuctionSheet sheet={advice.auction} notes={advice.notes} finder={finder} />
      </>
    );
  }
  if (advice.status !== "ready" || advice.best === null) {
    return (
      <>
        <NoAdvice advice={advice} />
        <Notes notes={advice.notes} />
      </>
    );
  }
  return <AdviceOptions advice={advice} mine={mine} odds={props.odds} finder={finder} />;
}

/** The best pick or the plan, and the other options. One shape whatever the card is, so that
 * the finder keeps its place, its text and its focus when the advice changes under it. */
function AdviceOptions(props: {
  readonly advice: AdviceView;
  readonly mine: boolean;
  readonly odds: OddsView;
  readonly finder: FinderCtx;
}) {
  const { advice, mine, finder } = props;
  const plan = advice.plan;
  const list = useBoxOnTop(finder.expanded, null, false);
  return (
    <div class="otc-fade" ref={list} data-open={finder.expanded || undefined}>
      <FillDefenders text={advice.fillDefenders} lead={advice.defendersLead === true} />
      <Dynasty banner={advice.dynasty} />
      {plan === null ? (
        <BestCard advice={advice} mine={mine} finder={finder} />
      ) : (
        <PlanCard advice={advice} plan={plan} finder={finder} />
      )}
      {finder.expanded ? (
        <AdviceFinder advice={advice} finder={finder} />
      ) : (
        <ListLine odds={props.odds} finder={finder} />
      )}
      {isFinding(finder.state) ? (
        <AdviceFound advice={advice} odds={props.odds} finder={finder} />
      ) : (
        <OtherOptions advice={advice} mine={mine} />
      )}
      <Notes notes={advice.notes} />
    </div>
  );
}

/** What the finder found among the options (true ranks kept), in the who-lasts table
 * and on the board. */
function AdviceFound(props: {
  readonly advice: AdviceView;
  readonly odds: OddsView;
  readonly finder: FinderCtx;
}) {
  const { advice, finder } = props;
  const table = props.odds.status === "ready" ? props.odds.rows : [];
  const found = find(finder.state, advice.listed, table, finder.board.taken, (row) => row.playerId);
  return (
    <>
      <OptionRows
        rows={found.rows}
        label={advice.oddsLabel}
        title={`Matches (${found.rows.length})`}
      />
      <Elsewhere odds={props.odds} rows={found.elsewhere} />
      <GoneList hits={found.gone} />
      <NoMatch found={found.none} state={finder.state} />
    </>
  );
}

/** Players not among the options but in the who-lasts table: his chance to last, and
 * nothing that would pass for a rank or a "vs best". */
function Elsewhere({ odds, rows }: { readonly odds: OddsView; readonly rows: readonly OddsRow[] }) {
  if (rows.length === 0) return null;
  return (
    <>
      <p class="otc-found-note">Not among our top options</p>
      <OddsTable odds={odds} rows={rows} name="Not among our top options" />
    </>
  );
}

/** Players already taken, and who took them. */
function GoneList({ hits }: { readonly hits: readonly GoneHit[] }) {
  const [up, more] = useShown(hits);
  if (hits.length === 0) return null;
  return (
    <>
      <ul class="otc-gonelist" aria-label="Already drafted">
        {up.map((hit) => (
          <li key={`${hit.playerId}-${hit.by}`}>
            <Player of={hit} name={hit.name} position={hit.position} playerId={hit.playerId} gone />
            <span class="otc-gone-by">Gone: {hit.by}</span>
          </li>
        ))}
      </ul>
      {more}
    </>
  );
}

/** What to say when nothing matched, and no more than is known: the lists are only the
 * options, the who-lasts table and the picks made, not every player there is. */
function noMatchText(state: FinderState): string {
  const typed = state.query.trim() !== "";
  if (!typed) return `No ${state.position ?? "player"} among the options`;
  if (state.position !== null) return `No ${state.position} by that name`;
  return "Nobody by that name in our lists";
}

function NoMatch({ found, state }: { readonly found: boolean; readonly state: FinderState }) {
  if (!found) return null;
  return (
    <p class="otc-found-note" role="status">
      {noMatchText(state)}
    </p>
  );
}

function OddsTab({ odds, finder }: { readonly odds: OddsView; readonly finder: FinderCtx }) {
  const tags = useContext(TagsContext);
  const canStar = useContext(StarContext) !== null;
  if (odds.status !== "ready") {
    return <Empty busy={odds.status === "pending"}>{odds.reason}</Empty>;
  }
  if (odds.rows.length === 0) return <Empty>No players left on the board.</Empty>;
  const finding = isFinding(finder.state);
  const found = find(finder.state, odds.rows, [], finder.board.taken, (row) => row.playerId);
  const list = myList(tags, odds.rows, finder.board.taken);
  // Offered once there is a list, or a way to start one.
  const mine = list.size > 0 || canStar;
  return (
    <div class="otc-fade">
      <Finder
        state={finder.state}
        onChange={finder.set}
        positions={positionsIn(odds.rows)}
        what="who lasts"
        {...(mine ? { mine: { on: finder.mine, count: list.size, onToggle: finder.setMine } } : {})}
      />
      <WaitTable
        chosen={finder.state.position}
        onPick={(position) => finder.set({ ...finder.state, position })}
      >
        <GoingLine odds={odds} chosen={finder.state.position} />
      </WaitTable>
      {mine && finder.mine ? (
        <MineList odds={odds} list={list} state={finder.state} canStar={canStar} />
      ) : (
        <OddsFound odds={odds} finding={finding} found={found} state={finder.state} />
      )}
      <PicksCredit from={odds.picksFrom} class="otc-found-note" />
      <Notes notes={odds.notes} />
    </div>
  );
}

/** How many of each position the room is expected to take before the person's pick, the
 * chosen position's count in the text's own color. Not announced: it changes with every pick. */
function GoingLine(props: { readonly odds: OddsView; readonly chosen: string | null }) {
  const going = goingBy(props.odds);
  if (going === null) return null;
  return (
    <p class="otc-going">
      <span class="otc-going-head">{goingHead(going)}</span>
      {going.positions.map((one) => (
        <span
          class="otc-going-one"
          key={one.position}
          data-chosen={one.position === props.chosen ? "true" : undefined}
        >
          <b class="num">{one.count}</b> {one.position}
        </span>
      ))}
    </p>
  );
}

/** The whole table, or what the finder kept of it. */
function OddsFound(props: {
  readonly odds: OddsView;
  readonly finding: boolean;
  readonly found: ReturnType<typeof find<OddsRow, OddsRow>>;
  readonly state: FinderState;
}) {
  const { odds, finding, found } = props;
  return (
    <>
      <OddsTable odds={odds} rows={finding ? found.rows : odds.rows} />
      {finding ? <GoneList hits={found.gone} /> : null}
      {finding ? <NoMatch found={found.none} state={props.state} /> : null}
    </>
  );
}

/** What to say where the list has nobody to show. */
function mineWords(list: MyList, state: FinderState, canStar: boolean): string | null {
  if (list.size === 0) {
    return canStar
      ? "Nobody on your list yet. Tap the star beside a player to put him on it."
      : "Nobody on your list. Mark your targets on the Board page before the draft.";
  }
  if (isFinding(state)) return `No ${state.position ?? "player"} like that on your list`;
  return list.gone.length === list.size ? "Everyone on your list has been taken." : null;
}

/** The person's own players: the ones still there with their chances, then the ones gone
 * with who took them. The position buttons and the name box narrow both. */
function MineList(props: {
  readonly odds: OddsView;
  readonly list: MyList;
  readonly state: FinderState;
  readonly canStar: boolean;
}) {
  const { odds, list, state } = props;
  const here = matching(list.here, state);
  // The face goes by our own key: the site's id can be another player's.
  const gone = matching(list.gone, state).map((hit) => ({
    ...hit,
    playerId: hit.key ?? hit.playerId,
  }));
  const words = here.length + gone.length === 0 ? mineWords(list, state, props.canStar) : null;
  const deep = list.unseen;
  return (
    <>
      <OddsTable odds={odds} rows={here} name="My list" />
      <GoneList hits={gone} />
      {words === null ? null : (
        <p class="otc-found-note" role="status">
          {words}
        </p>
      )}
      {deep > 0 && !isFinding(state) ? (
        <p class="otc-found-note">
          {deep === 1
            ? "1 more on your list is further down than this table goes."
            : `${deep} more on your list are further down than this table goes.`}
        </p>
      ) : null}
    </>
  );
}

/** How many names the list's line shows: one at a phone's width, three with room. */
const LINE_NAMES = { tight: 1, full: 3 } as const;

/** The end of the list's line: how many more are there, how many are gone. */
function lineRest(here: number, named: number, gone: number): string {
  const more = here - Math.min(here, named);
  const parts = [
    more > 0 ? `+${more}` : null,
    gone > 0 ? `${gone} gone` : null,
    here + gone === 0 ? "further down" : null,
  ];
  return parts.filter((part) => part !== null).join(" · ");
}

/** The line as a screen reader says it: every name shown at the widest, in words. */
function lineSaid(named: readonly OddsRow[], list: MyList, showNext: boolean): string {
  const more = list.here.length - named.length;
  const gone = list.gone.length;
  const said = [
    ...named.map((row) => {
      const chance = listChance(row, showNext);
      return chance === null ? row.name : `${row.name} ${percent(chance)} to last`;
    }),
    ...(more > 0 ? [`${more} more`] : []),
    ...(gone > 0 ? [`${gone} taken`] : []),
    ...(named.length + gone === 0 ? ["none in this table"] : []),
  ];
  return `My list: ${said.join(", ")}. Open my list.`;
}

/** One line on the Advice tab: the person's own players most likely to go first, each with
 * the chance he lasts, and how many are gone. A tap opens the list. It takes one line
 * whatever it says, so a pick doesn't move what is under it. */
function ListLine({ odds, finder }: { readonly odds: OddsView; readonly finder: FinderCtx }) {
  const tags = useContext(TagsContext);
  if (odds.status !== "ready") return null;
  const list = myList(tags, odds.rows, finder.board.taken);
  if (list.size === 0) return null;
  const named = mostAtRisk(list.here, odds.showNext, LINE_NAMES.full);
  const rest = (count: number): string => lineRest(list.here.length, count, list.gone.length);
  return (
    <button type="button" class="otc-mine-line" onClick={finder.openMine}>
      <span class="otc-sr">{lineSaid(named, list, odds.showNext)}</span>
      <span class="otc-mine-label" aria-hidden="true">
        <StarShape />
        My list
      </span>
      <span class="otc-mine-names" aria-hidden="true">
        {named.map((row, at) => {
          const chance = listChance(row, odds.showNext);
          return (
            <span
              class="otc-mine-one"
              key={row.playerId}
              data-wide={at >= LINE_NAMES.tight ? "true" : undefined}
              data-level={chance === null ? undefined : chanceLevel(chance)}
            >
              <span>{shortName(row.name, row.position)}</span>
              {chance === null ? null : <b class="num">{percent(chance)}</b>}
            </span>
          );
        })}
      </span>
      <span class="otc-mine-rest" data-wide="false" aria-hidden="true">
        {rest(LINE_NAMES.tight)}
      </span>
      <span class="otc-mine-rest" data-wide="true" aria-hidden="true">
        {rest(LINE_NAMES.full)}
      </span>
    </button>
  );
}

function OddsTable(props: {
  readonly odds: OddsView;
  readonly rows: readonly OddsRow[];
  readonly name?: string;
}) {
  const { odds } = props;
  const [up, more] = useShown(props.rows);
  const { week } = useAdviceByes();
  if (props.rows.length === 0) return null;
  const next = odds.nextLabel === null ? "Next pick" : `At ${odds.nextLabel}`;
  const following = odds.followingLabel === null ? "Pick after" : `At ${odds.followingLabel}`;
  return (
    <>
      <div
        class="otc-table"
        data-cols={odds.showNext ? "odds" : "odds-one"}
        role="table"
        aria-label={props.name ?? "Chance each player is still available"}
      >
        <div class="otc-row-head otc-label" role="row">
          <span role="columnheader">Player</span>
          <span role="columnheader" class="otc-right" aria-label="Avg pick">
            Avg
            <br />
            pick
          </span>
          {odds.showNext ? <span role="columnheader">{next}</span> : null}
          <span role="columnheader">{following}</span>
        </div>
        {up.map((row) => (
          <div class="otc-row" role="row" key={row.playerId}>
            <span role="cell" class="otc-starred">
              <Player
                of={row}
                playerId={row.playerId}
                name={row.name}
                position={row.position}
                injury={row.injury}
                team={row.nflTeam}
                sub={[row.nflTeam, byeWords(week(row.nflTeam))].filter(Boolean).join(" · ")}
                tagBelow
              />
              <Star playerId={row.playerId} name={row.name} />
            </span>
            <span class="otc-behind otc-right num" role="cell">
              {row.adp === null ? "–" : row.adp.toFixed(1)}
            </span>
            {odds.showNext ? (
              <span role="cell">
                <Chance chance={row.next} label={next} />
              </span>
            ) : null}
            <span role="cell">
              <Chance chance={row.following} label={following} />
            </span>
          </div>
        ))}
      </div>
      {more}
    </>
  );
}

function TeamPicker(props: {
  readonly view: PanelView;
  readonly onChooseSlot: (slot: number) => void;
  readonly finding?: boolean;
}) {
  if (props.finding === true) {
    return (
      <div class="otc-empty" role="status">
        <div>Finding your team…</div>
      </div>
    );
  }
  return (
    <div class="otc-empty otc-whose">
      <div>{props.view.slotProblem ?? "Which team is yours?"}</div>
      <div class="otc-picker">
        {props.view.teams.map((team) => (
          <button type="button" key={team.slot} onClick={() => props.onChooseSlot(team.slot)}>
            <span class="num">{team.slot}</span>
            <span class="otc-ellipsis">{team.name}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

const TABS: readonly { readonly id: TabId; readonly label: string }[] = [
  { id: "advice", label: "Advice" },
  { id: "odds", label: "Who lasts" },
  { id: "opponents", label: "Opponents" },
];

const BOARD_TAB = { id: "board", label: "Board" } as const;

const REPORT_TAB = { id: "report", label: "Report" } as const;

/** The tabs a board has: all of them, but no "who lasts" in an auction or once the draft
 * is over, when the draft report takes its place. */
function tabsFor(
  view: PanelView,
  hasBoardTab: boolean,
): readonly { readonly id: TabId; readonly label: string }[] {
  const lasts = view.hasOdds && view.report === null;
  const own = lasts ? TABS : TABS.filter((item) => item.id !== "odds");
  const tabs = hasBoardTab ? [...own, BOARD_TAB] : own;
  return view.report === null ? tabs : [...tabs, REPORT_TAB];
}

/** The chosen tab, which jumps to the draft report once, when a report (or the wait
 * for one) first shows: the report pops up as the draft ends. */
function useTab(view: PanelView, initial: TabId | undefined): [TabId, (tab: TabId) => void] {
  const [chosen, setTab] = useState<TabId>(initial ?? "advice");
  const opened = useRef<string | null>(null);
  const key = view.report?.status === "ready" ? view.report.key : (view.report?.status ?? null);
  useEffect(() => {
    if (key === null || opened.current === key) return;
    // Waiting, then the report itself: one jump when the wait shows, and it stays.
    const first = opened.current === null;
    opened.current = key;
    if (first) setTab("report");
  }, [key]);
  return [chosen, setTab];
}

/** The finder's state, kept here (not in a tab) so it survives the advice changing under
 * it and a change of tab, and cleared when a new pick puts the person on the clock: an
 * old filter must not hide the advice. It stays while other teams pick. */
function useFinder(
  board: FinderBoard,
  initial: FinderState | undefined,
  toOdds: () => void,
): FinderCtx {
  const [state, set] = useState<FinderState>(initial ?? NO_FINDER);
  const [mine, setMine] = useState(false);
  const [asked, setAsked] = useState(false);
  const [focusNow, setFocusNow] = useState(false);
  const cursor = useRef(false);
  const seen = useRef(board.mineKey);
  useEffect(() => {
    // Only a real key counts: a break in the turn (a pause, a lost feed) is a null and
    // must not make the same turn look new when it comes back.
    if (board.mineKey === null) return;
    if (board.mineKey !== seen.current) {
      // The old filter goes. The box stays, emptied, if the person is typing in it right
      // now: it must not vanish under the cursor and send the rest of the word to the page.
      set(NO_FINDER);
      if (!cursor.current) setAsked(false);
    }
    seen.current = board.mineKey;
  }, [board.mineKey]);
  // The box has taken the cursor as it appeared; later renders must not ask again.
  useEffect(() => {
    if (focusNow) setFocusNow(false);
  }, [focusNow]);
  const expanded = asked || isFinding(state);
  useBackCloses(expanded, () => {
    set(NO_FINDER);
    setAsked(false);
  });
  const open = () => setAsked(true);
  const toggle = () => {
    if (expanded) set(NO_FINDER);
    setAsked(!expanded);
    setFocusNow(!expanded);
  };
  const close = () => {
    if (expanded) toggle();
  };
  const hasCursor = (has: boolean) => {
    cursor.current = has;
  };
  const openMine = () => {
    setMine(true);
    toOdds();
  };
  return {
    ...{ state, set, board, expanded, focusNow, open, close, toggle, hasCursor },
    ...{ mine, setMine, openMine },
  };
}

/** What the panel shows, from the view and the tab the person chose. */
function panelParts(view: PanelView, chosen: TabId, hasBoardTab: boolean) {
  const tabs = tabsFor(view, hasBoardTab);
  // A tab the board doesn't have (the remembered "who lasts", in an auction) shows advice;
  // one left open as the draft ends shows the report.
  const over = chosen === "odds" && view.hasOdds && view.report !== null;
  const tab = tabs.some((item) => item.id === chosen) ? chosen : over ? "report" : "advice";
  const needsTeam = view.hasBoard && view.me === null && view.teams.length > 0;
  const hasTabs = view.hasBoard && (!needsTeam || view.report !== null || hasBoardTab);
  const behind = !view.advice.fresh && view.advice.landed === null;
  const stale = (tab === "advice" && behind) || (tab === "odds" && !view.odds.fresh);
  // The card says it for itself while it works out the person's pick: the line is then
  // kept for when the card has been scrolled away.
  const quiet = tab === "advice" && view.advice.pending !== null;
  return { tabs, tab, needsTeam, hasTabs, stale, quiet };
}

/** The columns beside the advice, of those there is room for: they need a board and a team
 * to be about, and the other teams' turns are over when the draft is. */
function railsFor(view: PanelView, space: Rails, showsTeam: boolean): Rails {
  // A big monitor with no board to show there has a computer's two columns.
  const room = space === "board" ? "both" : space;
  // With the team in the middle, a column of it beside it would say everything twice.
  if (!view.hasBoard || view.me === null || showsTeam) return "none";
  return room === "both" && view.clock?.mode === "complete" ? "team" : room;
}

/** Whether "Why" was tapped, kept for the panel's life: see `ReasonsOpen`. */
function useReasonsOpen(): readonly [boolean, () => void] {
  const [why, setWhy] = useState(false);
  return useMemo(() => [why, () => setWhy(true)] as const, [why]);
}

/** The person's team under the panel, or beside it where there is room. */
function TeamSide(props: {
  readonly me: PanelView["me"];
  readonly rails: Rails;
  readonly sheet: ReturnType<typeof useTeamSheet>;
  readonly picker: JSX.Element;
}): JSX.Element | null {
  const { me, rails, sheet, picker } = props;
  if (me === null) return null;
  if (rails === "none") return <TeamFooter me={me} sheet={sheet} />;
  return <TeamRail me={me} picker={picker} />;
}

/** The draft clock, once there is one. */
function PanelClock(props: { readonly panel: PanelProps; readonly now: JSX.Element | null }) {
  const { view, clockExtra, other } = props.panel;
  if (!view.clock) return null;
  return (
    <Clock
      clock={view.clock}
      behind={view.connection.tone === "problem"}
      extra={clockExtra}
      now={props.now}
      other={other}
      pickSeconds={props.panel.board?.pickSeconds ?? null}
    />
  );
}

/** The panel, keeping which way its Board tab is read. */
export function Panel(props: PanelProps): JSX.Element {
  const [boardView, setBoardView] = useState<BoardView>("grid");
  const ways = useMemo(() => [boardView, setBoardView] as const, [boardView]);
  return (
    <BoardViewContext.Provider value={ways}>
      <LimitsContext.Provider value={props.view.limits ?? {}}>
        <WaitContext.Provider value={props.waitCosts === true ? props.view.odds : null}>
          <AdviceByesProvider view={props.view}>
            <PanelFrame {...props} />
          </AdviceByesProvider>
        </WaitContext.Provider>
      </LimitsContext.Provider>
    </BoardViewContext.Provider>
  );
}

function PanelFrame(props: PanelProps): JSX.Element {
  const { view } = props;
  const [chosen, setTab] = useTab(view, props.initialTab);
  const ids = `otc${useId()}`;
  const { wide, parts, room } = useParts(props, chosen);
  const { tabs, tab, hasTabs } = parts;
  const sheet = useTeamSheet(`${ids}-sheet`, view.clock?.mode === "mine", view.me !== null);
  const finder = useFinder(view.finder, props.initialFinder, () => setTab("odds"));
  const showsTeam = view.yourTeam !== null && tab === "advice" && view.me !== null;
  const rails = wide ? "both" : railsFor(view, room, showsTeam);
  const now = useBlockNow(view, () => {
    setTab("advice");
    for (const part of [sheet, finder]) part.close(); // both would hide the card
  });
  const picker = (
    <TeamPicker
      view={view}
      onChooseSlot={props.onChooseSlot}
      finding={props.findingTeam === true}
    />
  );
  const open = sheet.open && rails === "none";
  const reasons = useReasonsOpen();

  return (
    <BlockCardRef.Provider value={now.watch}>
      <ReasonsOpen.Provider value={reasons}>
        <section
          class="otc"
          data-theme={props.theme}
          data-rails={rails}
          data-board={wide ? "" : undefined}
          data-testid="otc-panel"
          aria-label="Handcuff"
          onKeyDown={sheet.onKeyDown}
        >
          <Header
            connection={view.connection}
            onOpenSettings={props.onOpenSettings}
            onCollapse={props.onCollapse}
            ownPage={props.ownPage}
            leagueName={props.leagueName}
            extra={props.headExtra}
          />

          <PanelClock panel={props} now={now.line} />
          <div class="otc-main">
            <Taken
              board={props.board}
              view={view}
              onOpen={() => (wide ? undefined : setTab("board"))}
            />
            <Notices
              view={view}
              onRetry={props.onRetry}
              onCopy={props.onCopyDiagnostics}
              onOpenSettings={props.onOpenSettings}
            />
            <KeeperHint query={view.keepers} page={props.keepersPage} />
            <ByHandHint offer={view.byHand} onGo={props.onGoByHand} />

            {hasTabs ? <Tabs tabs={tabs} tab={tab} onChoose={setTab} ids={ids} /> : null}

            <Body
              panel={props}
              parts={parts}
              ids={ids}
              finder={finder}
              hidden={open}
              column={rails === "both"}
              picker={picker}
              onReport={() => setTab("report")}
            />

            {view.me !== null && open ? (
              <MySheet me={view.me} sheet={sheet} picker={picker} />
            ) : null}
            {tab === "advice" && !open ? props.underAdvice : null}
          </div>

          <Sides panel={props} {...{ wide, rails, sheet, picker, showsTeam }} />
        </section>
      </ReasonsOpen.Provider>
    </BlockCardRef.Provider>
  );
}

/** Where the draft board stands, and what the panel shows with it there or in a tab. */
function useParts(props: PanelProps, chosen: TabId) {
  const room = useRails(props.wholePage === true);
  const wide = hasBoardBeside(room, props);
  const parts = panelParts(props.view, chosen, props.board !== undefined && !wide);
  return { room, wide, parts };
}

/** The columns around the advice (under it, on a phone, the person's team alone). With the
 * team in the middle already, it is not said twice. */
function Sides(props: {
  readonly panel: PanelProps;
  readonly wide: boolean;
  readonly rails: Rails;
  readonly sheet: ReturnType<typeof useTeamSheet>;
  readonly picker: JSX.Element;
  readonly showsTeam: boolean;
}): JSX.Element {
  const { panel, wide, rails, sheet, picker, showsTeam } = props;
  const { view, board } = panel;
  return (
    <>
      {wide && board !== undefined ? <BoardColumn board={board} view={view} /> : null}
      {showsTeam ? null : <TeamSide me={view.me} {...{ rails, sheet, picker }} />}
      {rails === "both" && !wide ? <TurnRail opponents={view.opponents} /> : null}
    </>
  );
}

/** Whether the draft board stands beside the advice: room for it, a board that has turns,
 * and the person's team known. */
function hasBoardBeside(room: Rails, { board, view }: PanelProps): boolean {
  return room === "board" && board?.wide === true && view.hasBoard && view.me !== null;
}

/** The left part of a big monitor: the board, with the teams that pick before the person's
 * turn under it. */
function BoardColumn({ board, view }: { readonly board: PanelBoard; readonly view: PanelView }) {
  return (
    <div class="otc-board-col">
      <div class="otc-board-part">
        <PanelGuard words="The board stopped working">
          <BoardTab board={board} />
        </PanelGuard>
      </div>
      {view.clock?.mode === "complete" ? null : <TurnRail opponents={view.opponents} />}
    </div>
  );
}

/** Which way the Board tab is read, and the way to change it: kept by the panel, so the
 * line under the clock can open the tab on the picks since the person's own. */
const BoardViewContext = createContext<readonly [BoardView, (view: BoardView) => void]>([
  "grid",
  () => undefined,
]);

function BoardTab({ board }: { readonly board: PanelBoard }): JSX.Element {
  const [view, onView] = useContext(BoardViewContext);
  return board.body(view, onView);
}

/** The latest picks under the clock while it is someone else's turn; on the person's own
 * the advice keeps the room. It keeps its height, so a pick landing moves nothing. Not
 * announced: the clock already is, and a line per pick would talk over it. */
/** The strip shows who is up before the first pick too: the button must have words. */
function takenWords(taken: string, board: PanelBoard | undefined): string {
  return taken || (board?.strip ? "No picks yet" : "");
}

function Taken(props: {
  readonly board: PanelBoard | undefined;
  readonly view: PanelView;
  readonly onOpen: () => void;
}): JSX.Element | null {
  const [, onView] = useContext(BoardViewContext);
  const taken = props.board?.taken ?? null;
  if (taken === null || props.view.clock?.mode === "mine") return null;
  const since = props.board?.since ?? "";
  return (
    <button
      type="button"
      class="otc-taken"
      data-empty={taken === "" ? "true" : "false"}
      data-strip={props.board?.strip ? "" : undefined}
      disabled={taken === ""}
      title={taken || undefined}
      onClick={() => {
        if (since !== "") onView("since");
        props.onOpen();
      }}
    >
      <span class="otc-taken-names">{takenWords(taken, props.board)}</span>
      {props.board?.strip}
      {since === "" ? null : <span class="otc-taken-since">{since}</span>}
    </button>
  );
}

/** The line that says the advice is behind. It takes no room: a pick must not push the
 * advice down and up again under the reader's eyes (or finger). */
function Updating(props: {
  readonly auction: boolean;
  readonly quiet: boolean;
  readonly under?: boolean;
}): JSX.Element {
  return (
    <div
      class="otc-updating"
      role="status"
      data-quiet={String(props.quiet)}
      data-under={props.under === true ? "card" : undefined}
    >
      <span class="otc-spinner" data-size="small" aria-hidden="true" />
      Updating for the latest {props.auction ? "sale" : "pick"}…
    </div>
  );
}

/** Where {@link Updating} stands in an auction's sheet. */
const UnderCard = createContext<JSX.Element | null>(null);

function leadsWithCard(advice: AdviceView): boolean {
  if (advice.status !== "ready" || advice.auction === null) return false;
  return advice.auction.onBlock !== null || advice.auction.nominateFirst;
}

/** What {@link WithAdvice} says: over the advice while others pick, and under it on the
 * person's own turn, when the players lead. */
export function BeforePick(props: {
  readonly view: PanelView;
  readonly shown: boolean;
  readonly children: JSX.Element;
}): JSX.Element {
  const Said = useContext(WithAdvice);
  if (Said === null || !props.shown) return props.children;
  const said = <Said key="said" view={props.view} />;
  const list = <Fragment key="list">{props.children}</Fragment>;
  return <>{props.view.clock?.mode === "mine" ? [list, said] : [said, list]}</>;
}

/** The part that scrolls: the chosen tab, or the wait for a first board. */
function Body(props: {
  readonly panel: PanelProps;
  readonly parts: ReturnType<typeof panelParts>;
  readonly ids: string;
  readonly finder: FinderCtx;
  readonly hidden: boolean;
  /** The column of teams picking before the person is on screen. */
  readonly column: boolean;
  readonly picker: JSX.Element;
  readonly onReport: () => void;
}): JSX.Element {
  const { panel, parts, ids, finder } = props;
  const { view } = panel;
  const { tabs, tab, needsTeam, hasTabs, stale } = parts;
  // In an auction the player on the block, or the list to put up from on your turn, leads
  // the advice: the line about a sale goes under it, not over the time left.
  const under =
    stale && tab === "advice" && view.yourTeam === null && leadsWithCard(view.advice) ? (
      <Updating auction quiet={parts.quiet} under />
    ) : null;
  return (
    <div
      class="otc-body"
      {...bodyRole(ids, hasTabs ? tab : null)}
      data-stale={String(stale)}
      hidden={props.hidden}
      onScroll={markScrolled}
    >
      {stale && under === null ? <Updating auction={!view.hasOdds} quiet={parts.quiet} /> : null}
      {tab === "advice" && view.yourTeam !== null && view.me !== null ? (
        <YourTeam me={view.me} line={view.yourTeam.line} picker={props.picker} />
      ) : view.hasBoard ? (
        <UnderCard.Provider value={under}>
          {/* A tab that breaks leaves the tabs, the clock and the picks working, and
              another tab starts afresh. */}
          <PanelGuard key={tab} words={`${tabWords(tabs, tab)} stopped working`}>
            <BeforePick view={view} shown={tab === "advice" && !props.column}>
              <TabBody
                view={view}
                tab={tab}
                needsTeam={needsTeam}
                column={props.column}
                panel={panel}
                finder={finder}
                onReport={view.report === null ? null : props.onReport}
              />
            </BeforePick>
          </PanelGuard>
        </UnderCard.Provider>
      ) : (
        <Start
          connection={view.connection}
          onRetry={panel.onRetry}
          onOpenSettings={panel.onOpenSettings}
          onCopy={panel.onCopyDiagnostics}
        />
      )}
    </div>
  );
}

/** Set straight on the element: a scroll needn't draw the panel again. */
function markScrolled(event: Event): void {
  const body = event.currentTarget as HTMLElement;
  body.dataset["scrolled"] = String(body.scrollTop > 40);
}

/** The body's part on the page: the panel of the chosen tab (`tab`), or with no tabs a
 * plain named region. It scrolls, so a keyboard can reach it (tabIndex 0). */
function bodyRole(ids: string, tab: TabId | null): HTMLAttributes<HTMLDivElement> {
  return tab === null
    ? { role: "region", "aria-label": "Draft status", tabIndex: 0 }
    : {
        role: "tabpanel",
        id: `${ids}-panel`,
        "aria-labelledby": `${ids}-tab-${tab}`,
        tabIndex: 0,
      };
}

/** The tab's own name, as its button says it. */
function tabWords(tabs: readonly { id: TabId; label: string }[], tab: TabId): string {
  return tabs.find((item) => item.id === tab)?.label ?? "This tab";
}

/** The tab as a component, so that the guard around it catches what drawing it throws. */
function TabBody(props: {
  readonly view: PanelView;
  readonly tab: TabId;
  readonly needsTeam: boolean;
  readonly column: boolean;
  readonly panel: PanelProps;
  readonly finder: FinderCtx;
  readonly onReport: (() => void) | null;
}): JSX.Element {
  const panel = { ...props.panel, column: props.column };
  return bodyFor(props.view, props.tab, props.needsTeam, panel, props.finder, props.onReport);
}

/** Where "See your team" leads: the league's own team for an ESPN draft, which choosing the
 * league by its address brings up. None for a draft of no league. */
function teamPageOf(
  report: { readonly inLeague: boolean; readonly espnLeague?: string },
  page: string | undefined,
): string | null {
  if (!report.inLeague || page === undefined) return null;
  return report.espnLeague === undefined ? page : `${page}#lineup/espn/${report.espnLeague}`;
}

/** What the panel's body shows once there is a board: the team picker, or a tab. */
function bodyFor(
  view: PanelView,
  tab: TabId,
  needsTeam: boolean,
  props: Pick<
    PanelProps,
    "onChooseSlot" | "onSayPresence" | "findingTeam" | "teamPage" | "board"
  > & {
    readonly column: boolean;
  },
  finder: FinderCtx,
  onReport: (() => void) | null,
): JSX.Element {
  const { onChooseSlot, onSayPresence } = props;
  if (tab === "report" && view.report !== null) {
    const teamPage = teamPageOf(view.report, props.teamPage);
    return <ReportTab report={view.report} teamPage={teamPage} />;
  }
  if (tab === "board" && props.board !== undefined) return <BoardTab board={props.board} />;
  if (needsTeam) {
    return (
      <TeamPicker view={view} onChooseSlot={onChooseSlot} finding={props.findingTeam === true} />
    );
  }
  if (tab === "advice") {
    return (
      <AdviceTab
        advice={view.advice}
        mine={view.clock?.mode === "mine"}
        odds={view.odds}
        finder={finder}
        onReport={onReport}
      />
    );
  }
  if (tab === "odds") return <OddsTab odds={view.odds} finder={finder} />;
  return (
    <OpponentsTab
      opponents={view.opponents}
      hasMe={view.me !== null}
      onSayPresence={onSayPresence}
      column={props.column}
    />
  );
}

/** The head's name: the league's, on the page that says it, else ours. */
function Brand({ league }: { readonly league: string | undefined }): JSX.Element {
  return (
    <div class="otc-brand display" data-league={league === undefined ? undefined : ""}>
      <Logo />
      {league === undefined ? (
        <span>Handcuff</span>
      ) : (
        <span class="otc-league" dir="auto" title={league}>
          {league}
        </span>
      )}
    </div>
  );
}

function Header(props: {
  readonly connection: ConnectionView;
  readonly onOpenSettings: (() => void) | undefined;
  readonly onCollapse: (() => void) | undefined;
  readonly ownPage?: boolean | undefined;
  readonly leagueName?: string | undefined;
  readonly extra?: ComponentChildren;
}) {
  return (
    <header class="otc-head">
      <Brand league={props.leagueName} />
      <div class="otc-head-right">
        <span class="otc-status" role="status" data-label={props.connection.label}>
          <span class="otc-dot" data-tone={props.connection.tone} aria-hidden="true" />
          <span class="otc-status-word">{props.connection.label}</span>
        </span>
        {props.extra}
        {props.onOpenSettings ? (
          <button
            type="button"
            class="otc-icon-btn"
            aria-label={props.ownPage ? "Your drafts" : "Settings"}
            title={props.ownPage ? "Your drafts" : undefined}
            onClick={props.onOpenSettings}
          >
            <svg
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2.2"
              stroke-linecap="round"
              aria-hidden="true"
            >
              {props.ownPage ? (
                <path d="M19 12H5M11 6l-6 6 6 6" />
              ) : (
                <>
                  <path d="M4 7h10M18 7h2M4 17h2M10 17h10" />
                  <circle cx="16" cy="7" r="2" />
                  <circle cx="8" cy="17" r="2" />
                </>
              )}
            </svg>
          </button>
        ) : null}
        {props.onCollapse ? (
          <button
            type="button"
            class="otc-icon-btn"
            aria-label="Collapse panel"
            data-otc-focus="fold"
            onClick={props.onCollapse}
          >
            <svg
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2.4"
              stroke-linecap="round"
              aria-hidden="true"
            >
              <path d="M9 6l6 6-6 6" />
            </svg>
          </button>
        ) : null}
      </div>
    </header>
  );
}

/** The board has stayed behind: carry the board the server has to the Practice page, to go on
 * entering picks by hand there. The live draft keeps running, so nothing is lost if the
 * feed comes back. */
function ByHandHint(props: {
  readonly offer: ByHandOffer | null;
  readonly onGo: ((offer: ByHandOffer) => void) | undefined;
}) {
  const { offer, onGo } = props;
  const [opened, setOpened] = useState(false);
  if (offer === null || onGo === undefined) return null;
  return (
    <div class="otc-notice" data-kind="info" data-testid="by-hand-offer">
      <span>
        {opened
          ? "Opened in a new tab, which holds what you enter. Pressing again makes another copy of the board as it is now."
          : "Still behind? Go on from this board by entering the rest yourself. It opens in a new tab and this draft keeps running."}
      </span>
      <button
        type="button"
        class="otc-btn"
        onClick={() => {
          setOpened(true);
          onGo(offer);
        }}
      >
        {opened ? "Open another copy" : "Go on by hand"}
      </button>
    </div>
  );
}

/** Before a keeper league's draft: where to see which keepers are worth their cost. */
function KeeperHint(props: { readonly query: string | null; readonly page: string | undefined }) {
  if (props.query === null) return null;
  return (
    <div class="otc-notice" data-kind="info">
      <span>
        Keeper league: see which of your players are worth the pick they cost on{" "}
        {props.page === undefined ? (
          "the Handcuff dashboard's Keepers page."
        ) : (
          <a href={`${props.page}${props.query}`} target="_blank" rel="noopener noreferrer">
            the Keepers page
          </a>
        )}
      </span>
    </div>
  );
}

function LostWords({ connection }: { readonly connection: ConnectionView }) {
  if (connection.alert === undefined) {
    return <span class="otc-notice-words">{connection.detail}</span>;
  }
  // The alert's words stay the same, so a screen reader says them once; the count
  // changes every second and is not read out.
  return (
    <span class="otc-notice-words">
      <span role="alert">{connection.alert}</span>{" "}
      <span aria-live="off">{connection.counting}</span>
    </span>
  );
}

/** The connection's trouble, over the board that is kept showing. */
function LostNotice(props: Parameters<typeof Notices>[0]) {
  const { connection, clock } = props.view;
  // Shorter words take their place on a phone, on the person's own turn.
  const turn = clock?.mode === "mine" && connection.lostFor !== undefined;
  return (
    <div
      class="otc-notice"
      role={connection.alert === undefined ? "alert" : undefined}
      data-stacked="true"
      data-turn={turn && (connection.lostFor ?? 0) >= 1 ? "true" : "false"}
    >
      {turn ? (
        <span class="otc-notice-short" aria-hidden="true">
          Connection lost {agoWords(connection.lostFor ?? 0)}. Check the draft room before you pick.
        </span>
      ) : null}
      <LostWords connection={connection} />
      {connection.canRetry ? (
        <button type="button" class="otc-btn" onClick={props.onRetry}>
          {connection.retryLabel ?? "Try again"}
        </button>
      ) : null}
      {connection.settingsLabel !== undefined && props.onOpenSettings ? (
        <button type="button" class="otc-btn" onClick={props.onOpenSettings}>
          {connection.settingsLabel}
        </button>
      ) : null}
      {(connection.lostFor ?? 0) >= DIAGNOSTICS_AFTER_SECONDS ? (
        <div class="otc-notice-extra">
          <CopyDiagnostics onCopy={props.onCopy} />
        </div>
      ) : null}
    </div>
  );
}

/** The connection's trouble (once there is a board to keep showing), then the notices
 * that belong to no tab. */
function Notices(props: {
  readonly view: PanelView;
  readonly onRetry: () => void;
  readonly onCopy: (() => Promise<boolean>) | undefined;
  readonly onOpenSettings?: (() => void) | undefined;
}) {
  const { connection, hasBoard, notices } = props.view;
  return (
    <>
      {connection.detail !== null && hasBoard ? <LostNotice {...props} /> : null}
      {notices.map((notice) => (
        <div class="otc-notice" data-kind="info" key={notice}>
          <span>{notice}</span>
        </div>
      ))}
    </>
  );
}

function Tabs(props: {
  readonly tabs: readonly { readonly id: TabId; readonly label: string }[];
  readonly tab: TabId;
  readonly onChoose: (tab: TabId) => void;
  /** The panel's id prefix: tab `x` is `${ids}-tab-x`, the panel `${ids}-panel`. */
  readonly ids: string;
}) {
  const { tabs, tab, ids } = props;
  /** The arrow keys move between tabs (and choose), as a tab list's do. */
  const onKeyDown = (event: KeyboardEvent): void => {
    const at = tabs.findIndex((item) => item.id === tab);
    const to = tabKey(event.key, at, tabs.length);
    if (to === null) return;
    event.preventDefault();
    const next = tabs[to];
    if (next === undefined) return;
    props.onChoose(next.id);
    const list = event.currentTarget as HTMLElement | null;
    list?.querySelector<HTMLElement>(`[data-tab="${next.id}"]`)?.focus();
  };
  return (
    <div class="otc-tabs" role="tablist" aria-label="Views" onKeyDown={onKeyDown}>
      {tabs.map((item) => {
        const on = tab === item.id;
        return (
          <button
            type="button"
            role="tab"
            class="otc-tab"
            key={item.id}
            id={`${ids}-tab-${item.id}`}
            data-tab={item.id}
            aria-selected={on ? "true" : "false"}
            aria-controls={`${ids}-panel`}
            tabIndex={on ? 0 : -1}
            onClick={() => props.onChoose(item.id)}
          >
            {item.label}
          </button>
        );
      })}
    </div>
  );
}

function Connecting(props: { readonly connection: ConnectionView }): JSX.Element {
  const { detail, label } = props.connection;
  const trying = label === "Reconnecting" ? label : "Connecting";
  return <Waiting whole>{detail ?? `${trying} to the draft…`}</Waiting>;
}

/** Before the first board: the wait for it, or what went wrong, with the buttons
 * (try again, the settings) that can help right under it. */
function Start(props: {
  readonly connection: ConnectionView;
  readonly onRetry: () => void;
  readonly onOpenSettings: (() => void) | undefined;
  readonly onCopy: (() => Promise<boolean>) | undefined;
}) {
  const { connection } = props;
  if (connection.tone !== "problem" && connection.tone !== "ended") {
    return <Connecting connection={connection} />;
  }
  const settings = connection.needsSettings && props.onOpenSettings;
  // A draft that can't be found is not mended by trying again: the other way is the main one.
  const [main, other] =
    connection.chooseAnother && settings ? [undefined, "true"] : ["true", undefined];
  const actions =
    connection.canRetry || settings || props.onCopy ? (
      <div class="otc-empty-actions">
        {connection.canRetry ? (
          <button type="button" class="otc-btn" data-primary={main} onClick={props.onRetry}>
            Try again
          </button>
        ) : null}
        {settings ? (
          <button type="button" class="otc-btn" data-primary={other} onClick={props.onOpenSettings}>
            {connection.settingsLabel ?? "Open settings"}
          </button>
        ) : null}
        <CopyDiagnostics onCopy={props.onCopy} />
      </div>
    ) : null;
  return <Empty actions={actions}>{connection.detail ?? connection.label}</Empty>;
}

/** A button that copies the connection's diagnostics (never the key) and says so. */
function CopyDiagnostics(props: { readonly onCopy: (() => Promise<boolean>) | undefined }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const { onCopy } = props;
  if (onCopy === undefined) return null;
  const label =
    state === "copied" ? "Copied" : state === "failed" ? "Couldn't copy" : "Copy diagnostics";
  return (
    <button
      type="button"
      class="otc-btn"
      onClick={() => {
        void onCopy().then((ok) => setState(ok ? "copied" : "failed"));
      }}
    >
      {label}
    </button>
  );
}

/** "You're up: NAME" for the folded panel on the person's turn, once the advice is for
 * the board on screen (an auction's sheet has no one pick, so it stays as it was). */
function youAreUp(view: PanelView): string | null {
  const { clock, advice } = view;
  if (clock?.mode !== "mine" || advice.status !== "ready" || !advice.fresh) return null;
  if (advice.auction !== null || advice.best === null) return null;
  if (advice.defendersLead) return "You're up: fill a defender";
  return `You're up: ${advice.best.name}${advice.checking ? " so far" : ""}`;
}

/** The collapsed panel: a small button that says whose turn it is. */
/** The clock's words on the folded panel: the wait for a start says how long. */
function pillWords(clock: ClockView): string {
  return clock.startSeconds === undefined
    ? clock.headline
    : `${clock.headline} ${clockText(clock.startSeconds)}`;
}

export function Pill(props: {
  readonly view: PanelView;
  readonly theme?: PanelTheme | undefined;
  readonly onExpand: () => void;
}): JSX.Element {
  const { clock, connection, boardBehind } = props.view;
  const ready = props.view.report?.status === "ready";
  // Folded, this is all the person sees: a turn read off a board that has stopped
  // updating must not pass for the live one.
  const trouble =
    ready || clock?.mode === "complete"
      ? null
      : connection.tone === "problem"
        ? connection.label
        : boardBehind
          ? "Board may be behind"
          : null;
  const up = youAreUp(props.view);
  const text = ready
    ? "Draft report ready"
    : (trouble ?? up ?? (clock === null ? connection.label : pillWords(clock)));
  return (
    <button
      type="button"
      class="otc-pill"
      data-otc-focus="pill"
      data-theme={props.theme}
      data-mode={trouble === null ? (clock?.mode ?? "") : ""}
      onClick={props.onExpand}
      aria-label={`Handcuff: ${text}. Open panel`}
    >
      <Logo size={18} />
      <span>{text}</span>
    </button>
  );
}

export { tabKey };
