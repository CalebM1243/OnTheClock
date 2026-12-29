/**
 * The Draft page before a draft (#1421): one card with the league, the countdown as its big
 * figure, the date, the person's spot in the order and the one amber button; what is left to
 * do; the other drafts that are coming; and the link box, folded away.
 */
import type { ComponentChildren, JSX } from "preact";
import { AddToCalendar } from "../site/AddToCalendar";
import { pickNumber } from "../site/pick-number";
import { useEffect, useState } from "preact/hooks";

import { ordinal } from "../core/ordinal";
import { Icon } from "../site/Icon";
import { canPractice } from "../site/can-practice";
import { practiceHref } from "../site/practice-link";
import { LaterRoad, inRoadMonths } from "../site/road-later";
import type { DraftNight } from "./draft-night";
import { useCountdown, type Countdown } from "./countdown";
import type { LeagueDetails, NextLeague } from "./lobby-read";
import { draftWhen, type NextDraft } from "./next-drafts";

/** "today, 7:00 PM CDT" or "Sat, Aug 28, 7:00 PM CDT", in the reader's time zone. */
function fullDate(ms: number): string {
  const today = new Date(ms).toDateString() === new Date().toDateString();
  const time = { hour: "numeric", minute: "2-digit", timeZoneName: "short" } as const;
  if (today) return `today, ${new Date(ms).toLocaleTimeString("en-US", time)}`;
  return new Date(ms).toLocaleString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    ...time,
  });
}

/** Kinds of countdown that read as a time still to go: "Draft in 14 days", as the League page
 * says it (#1832). The last hour's clock and the words stand alone. */
const IN_KINDS: readonly Countdown["kind"][] = ["days", "hours"];

function Figure(props: { readonly shown: Countdown }): JSX.Element {
  const { shown } = props;
  // A timer is not read out as it runs (its live setting is off); the date under it says
  // the same to a screen reader, once.
  return (
    <p class="otd-count" role="timer" data-kind={shown.kind}>
      {IN_KINDS.includes(shown.kind) ? <small class="otd-count-in">Draft in </small> : null}
      {shown.parts.length === 0
        ? shown.words
        : shown.parts.map((part, i) => (
            <span key={part.unit}>
              {i === 0 ? "" : " "}
              <b>{part.number}</b>
              {part.unit === "" ? null : <small> {part.unit}</small>}
            </span>
          ))}
    </p>
  );
}

function dateLine(league: NextLeague, start: number | null, kind: Countdown["kind"]): string {
  const site = { espn: "ESPN", sleeper: "Sleeper", yahoo: "Yahoo" }[league.platform];
  if (kind === "on") return "Your draft is running.";
  if (start === null) return `The date shows here once it is set on ${site}.`;
  const date = fullDate(start);
  return kind === "late" || kind === "starting" ? `Was due ${date}` : `Starts ${date}`;
}

const ROUNDS = [1, 2, 3, 4, 5, 6] as const;
/** More teams than this and the strip no longer fits a small phone: the words say it. */
const MOST_TEAMS = 14;

/** The league's real board with the person's picks lit: its first round on a phone, six on
 * a computer. Decoration: the words beside it say the spot. */
function OrderBoard(props: { readonly details: LeagueDetails }): JSX.Element | null {
  const { teams, slot, linear, auction } = props.details;
  // Without an order nothing on it would be the person's.
  if (teams === null || teams > MOST_TEAMS || auction || !slot) return null;
  return (
    <div
      class="otd-order"
      aria-hidden="true"
      style={{ gridTemplateColumns: `repeat(${teams}, minmax(0, 1fr))` }}
    >
      {ROUNDS.flatMap((round) =>
        Array.from({ length: teams }, (_, i) => (
          <span key={`${round}.${i}`} data-round={round} data-yours={i + 1 === slot}>
            {pickNumber(teams, linear, round, i + 1)}
          </span>
        )),
      )}
    </div>
  );
}

function spotLine(details: LeagueDetails): JSX.Element | null {
  const { slot, teams, auction } = details;
  if (auction) return <p class="otd-spot">Auction draft</p>;
  if (slot === undefined) return null;
  if (slot === null)
    return (
      <p class="otd-spot" data-unset>
        Draft order not set yet
      </p>
    );
  return (
    <p class="otd-spot">
      You pick <strong>{ordinal(slot)}</strong>
      {teams === null ? "" : ` of ${teams}`}
    </p>
  );
}

const ESPN_OPENS = "Open the draft room on your computer. Your draft appears here by itself.";

/** From the last hour on, practicing is the wrong thing to offer. */
const near = (kind: Countdown["kind"]): boolean =>
  kind === "clock" || kind === "starting" || kind === "late" || kind === "on";

/** A day or more ahead, or with no date yet: the draft's room has nothing in it to follow. */
const early = (kind: Countdown["kind"]): boolean => kind === "days" || kind === "none";

/** The one amber button: the draft on its day, practice before it. An ESPN draft shows up here
 * once its room is open on ESPN: close to the draft that room is all there is to say. */
function MainButton(props: {
  readonly league: NextLeague;
  readonly kind: Countdown["kind"];
  readonly live: JSX.Element | null;
  readonly onFollow: (draftId: string, leagueId: string) => void;
}): JSX.Element {
  const { leagueId, draftId, platform, offline } = props.league;
  if (props.live !== null) return props.live;
  // A league no practice draft can copy gets the Board instead, not a dead end (#1566).
  const practice = canPractice({ teams: props.league.teams, ...props.league.shape });
  if (draftId !== null) {
    const first = practice && early(props.kind);
    const open = (
      <button
        type="button"
        class={first ? "ot-btn otd-sheet" : "otd-follow-league"}
        onClick={() => props.onFollow(draftId, leagueId)}
      >
        Open the draft
      </button>
    );
    return first ? (
      <>
        <a class="otd-follow-league" href={practiceHref(platform, leagueId)}>
          Practice this draft
        </a>
        {open}
      </>
    ) : (
      open
    );
  }
  if (near(props.kind) && !offline) return <p class="otd-espn-now">{ESPN_OPENS}</p>;
  return (
    <>
      <a
        class="otd-follow-league"
        href={practice ? practiceHref(platform, leagueId) : "/app/board/"}
      >
        {practice ? "Practice this draft" : "Look over the players"}
      </a>
      <p class="otd-espn-how">
        {offline
          ? "Your league drafts offline, so there is no draft room to follow."
          : "Your ESPN draft appears here when you open the draft room on your computer with the extension on."}
      </p>
    </>
  );
}

/** Only while the draft is ahead and has a date. */
function DraftCalendar(props: {
  readonly league: NextLeague;
  readonly start: number | null;
  readonly kind: Countdown["kind"];
}): JSX.Element | null {
  const { league, start, kind } = props;
  if (start === null || kind === "on" || start <= Date.now()) return null;
  return (
    <AddToCalendar
      name={league.name}
      league={`${league.platform}-${league.leagueId}`}
      startMs={start}
    />
  );
}

export function LeadCard(props: {
  readonly league: NextLeague;
  readonly details: LeagueDetails;
  /** An ESPN draft that is live now: it takes the button's place, so nothing moves for it. */
  readonly live?: JSX.Element | null | undefined;
  /** The way on to this year's league, when the chosen one is last year's: the last line. */
  readonly after?: JSX.Element | null;
  /** Only with other drafts to come: opens this league's cheat sheet. */
  readonly onSheet?: (() => void) | undefined;
  /** "Your two drafts overlap: …". */
  readonly clash?: string | undefined;
  /** Inside another draft's opened row, which has the name already (OtherCards.tsx). */
  readonly bare?: boolean;
  readonly onFollow: (draftId: string, leagueId: string) => void;
}): JSX.Element {
  const { league, details, live = null, bare = false, onSheet, clash } = props;
  const shown = useCountdown(details.start, league.onNow);
  const Box = bare ? "div" : "section";
  return (
    <Box
      class={bare ? "otd-lead" : "ots-card otl-topcard otd-lead"}
      {...(bare ? {} : { "aria-labelledby": "otd-lead-title" })}
    >
      <div class="otd-lead-words">
        {bare ? null : <h2 id="otd-lead-title">{league.name}</h2>}
        <Figure shown={shown} />
        <p class="otd-date">{dateLine(league, details.start, shown.kind)}</p>
        {clash === undefined ? null : <p class="otd-clash">{clash}</p>}
        <DraftCalendar league={league} start={details.start} kind={shown.kind} />
      </div>
      {league.keeps === true ? null : <OrderBoard details={details} />}
      <div class="otd-lead-go">
        {league.offline === true ? null : spotLine(details)}
        <MainButton league={league} kind={shown.kind} live={live} onFollow={props.onFollow} />
        {onSheet === undefined ? null : (
          <button type="button" class="ot-btn otd-sheet" onClick={onSheet}>
            Cheat sheet
          </button>
        )}
        {props.after}
      </div>
    </Box>
  );
}

/** The drafts after the first, soonest first. */
export function OtherDrafts(props: {
  readonly drafts: readonly NextDraft[];
  readonly onFollow: (draftId: string, leagueId: string) => void;
}): JSX.Element | null {
  if (props.drafts.length === 0) return null;
  const now = Date.now();
  return (
    <section class="ots-card otd-others" aria-labelledby="otd-others-title">
      <h2 id="otd-others-title">Your other drafts</h2>
      <ul class="otd-rows">
        {props.drafts.map((draft) => (
          <li key={draft.leagueId}>
            {draft.platform === "espn" ? (
              // No number to follow: ESPN's draft shows up once its room is open.
              <a href={practiceHref("espn", draft.leagueId)}>
                {draft.name}
                <small>{draftWhen(draft, now)}</small>
              </a>
            ) : (
              <button type="button" onClick={() => props.onFollow(draft.draftId, draft.leagueId)}>
                {draft.name}
                <small>{draftWhen(draft, now)}</small>
              </button>
            )}
            <Icon name="chevron-right" />
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Following a draft that isn't one of the person's leagues: closed until it is wanted, or
 * until something in it has to be seen (`show`: a message, a link brought back). */
export function OtherDraftFold(props: {
  readonly show: boolean;
  /** An ESPN person's own draft needs no link: the box is for a Sleeper one. */
  readonly espn?: boolean;
  readonly children: ComponentChildren;
}): JSX.Element {
  const [open, setOpen] = useState(props.show);
  useEffect(() => {
    if (props.show) setOpen(true);
  }, [props.show]);
  return (
    <details
      class="ots-card otd-other"
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>
        {props.espn ? "Follow a Sleeper draft instead" : "Follow a different draft"}
      </summary>
      {props.children}
    </details>
  );
}

/** While August's games are on (#2710). */
export function PreseasonNow(): JSX.Element | null {
  const [now] = useState(() => Date.now());
  if (new Date(now).getUTCMonth() !== 7) return null;
  return (
    <section class="ots-card otd-summer">
      <a class="otd-preseason" href="/app/preseason/">
        Preseason games: who played, and who got the ball
      </a>
    </section>
  );
}

/** The off-season's road (#2706), under a page with no draft date. */
export function RoadLater(props: {
  /** What the page is about: a dated draft, one just done and a read under way have no road. */
  readonly night: Pick<DraftNight, "kind" | "stage" | "dated">;
}): JSX.Element | null {
  const { kind, stage, dated } = props.night;
  const [now] = useState(() => Date.now());
  // The road's room is kept from the first draw, so the page's foot never shows and then
  // moves down.
  const room = inRoadMonths(now) && stage !== "after" && dated !== true;
  return room ? (
    <div class="otd-road-room">
      <LaterRoad now={now} wanted={kind !== "reading"} />
    </div>
  ) : null;
}
