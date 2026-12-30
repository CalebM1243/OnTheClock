/**
 * What the first tab shows until the league has drafted: the person's own draft. Lineup,
 * Waivers and Trades say when they open and lead here (`BeforeDraftTab`).
 * When it is, which spot is theirs, one button (practice in this league; the draft itself
 * once it is on or today), the players who usually go around their pick, and what is left
 * to do before the night. Until the league's own numbers are read, or when they can't be,
 * the page says only what is known: the draft hasn't happened.
 */
import { practiceHref } from "../site/practice-link";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { ordinal } from "../core/format";
import { isNear, useCountdown, type Countdown } from "../dashboard/countdown";
import { AddToCalendar } from "../site/AddToCalendar";
import { Empty } from "../site/Empty";
import { readDraftReadings } from "../site/draft-reading";
import { LeftToDo, type Also } from "../site/LeftToDo";
import { TeamDisc } from "../site/TeamDisc";
import { describeSetup, type LeagueSetup } from "../site/league-setup";
import { ago, dateWords, daysBetween, leagueKey, loadReady } from "../site/ready";
import { READY_HREF } from "../site/links-to";
import { AroundPickCard } from "./AroundPick";
import { FirstRounds } from "./FirstRounds";
import type { PracticeFetch } from "../practice/load";
import type { Asked } from "./first-rounds";
import { loadDraftDay, type DraftDay } from "./draft-day";
import { STATE_TIMEOUT_MS, type LeagueState } from "./draft-state";
import { loadChoice, oldReadText } from "./load";
import type { TabProps } from "./types";

type Waiting = Extract<LeagueState, { kind: "pre-draft" | "drafting" }>;

export interface BeforeDraftProps extends Pick<
  TabProps,
  "serverUrl" | "storage" | "fetch" | "token" | "platform" | "now" | "onOpenTab"
> {
  /** The tab this stands in: "week", "lineup", "waivers" or "trade". */
  readonly tab: string;
  readonly state: Waiting;
  readonly leagueId: string | null;
  readonly espnId: string | null;
}

type Dated = Pick<DraftDay, "facts">;
type Read = { readonly day: DraftDay | null; readonly waiting: boolean };

/** The league's draft date, spot and settings; `waiting` until they are in, for a short
 * while: a slow answer never holds the page back. */
function useDraftDay(props: BeforeDraftProps): Read {
  const { serverUrl, storage, fetch, token, platform, leagueId, espnId, now } = props;
  const [read, setRead] = useState<Read>({ day: null, waiting: true });
  useEffect(() => {
    const user = loadChoice(storage)?.username ?? "";
    const league =
      platform === "sleeper"
        ? leagueId === null || user === ""
          ? null
          : ({ kind: "sleeper", id: leagueId, user } as const)
        : espnId === null
          ? null
          : ({ kind: "espn", id: espnId } as const);
    if (league === null) {
      setRead({ day: null, waiting: false });
      return undefined;
    }
    let live = true;
    const late = setTimeout(() => setRead((was) => ({ ...was, waiting: false })), STATE_TIMEOUT_MS);
    void loadDraftDay({ fetch, serverUrl, token, storage, now, league }).then((day) => {
      if (live) setRead({ day, waiting: false });
    });
    return () => {
      live = false;
      clearTimeout(late);
    };
  }, [serverUrl, fetch, token, platform, leagueId, espnId]);
  return read;
}

/** Whole days until the draft; null without a date, or once it is past. */
function daysLeft(day: Dated | null, now: number): number | null {
  const date = day?.facts.dateMs ?? null;
  if (date === null) return null;
  const days = daysBetween(now, date);
  return days < 0 ? null : days;
}

/** The card's big line: one line on a narrow phone, so 20 characters at most (#1633). Once
 * the draft's time has come it says what the Draft page's countdown says. */
function headline(props: BeforeDraftProps, day: Dated | null, at?: Countdown): string {
  if (props.state.kind === "drafting") return "Draft on now";
  if (at?.kind === "starting" || at?.kind === "late") return at.words;
  const days = daysLeft(day, props.now());
  if (days === null) return "Not drafted yet";
  return days === 0 ? "Draft today" : days === 1 ? "Draft tomorrow" : `Draft in ${days} days`;
}

/** A read kept for weeks before the draft: the draft may have happened since. */
function oldReadAt(state: Waiting): string | null {
  const readAt = state.kind === "pre-draft" ? (state.readAt ?? null) : null;
  return oldReadText(readAt, Date.now()) === "" ? null : readAt;
}

/** The same, as a sentence, for the other tabs' one line. */
function inWords(props: BeforeDraftProps, day: Dated | null): string {
  const { state } = props;
  if (state.kind === "drafting") return "Your draft is on now";
  const days = daysLeft(day, props.now());
  if (days !== null) {
    return `Your draft is ${days === 0 ? "today" : days === 1 ? "tomorrow" : `in ${days} days`}`;
  }
  // A read kept for weeks before the draft: the draft may have happened since.
  return oldReadText(state.readAt ?? null, Date.now()) !== ""
    ? "Your draft hadn't happened when ESPN was last read"
    : "Your draft hasn't happened yet";
}

function dateLine(props: BeforeDraftProps, day: Dated | null): string {
  if (props.state.kind === "drafting") return "Handcuff can help while it runs.";
  const site = props.platform === "espn" ? "ESPN" : "Sleeper";
  const old = daysLeft(day, props.now()) === null ? oldReadAt(props.state) : null;
  if (old !== null) {
    const read = new Date(old).toLocaleDateString("en-US", { month: "short", day: "numeric" });
    return `As ${site} stood on ${read}.`;
  }
  if (day === null) return "Until week 1, Handcuff helps you draft.";
  const date = day.facts.dateMs;
  if (date === null) return `No date set on ${site} yet.`;
  const words = dateWords(date);
  return daysLeft(day, props.now()) === null ? `The date on ${site} was ${words}.` : words;
}

/** Whose draft it is: the team's disc, its league's size and scoring, and its spot. */
function MySpot(props: { readonly setup: LeagueSetup; readonly name: string }): JSX.Element {
  const { setup, name } = props;
  const spot = setup.auction ? 0 : setup.slot;
  const kind = describeSetup({ ...setup, slot: 0 });
  return (
    <div class="otl-spot">
      <TeamDisc team={spot || 1} name={name} mine size="l" plain />
      <span class="otl-team-words">
        <strong class="otl-spot-name">{name}</strong>
        <span class="otl-league-meta">{kind}</span>
        {setup.auction || spot > 0 ? null : (
          <span class="otl-league-meta">Draft order not set yet</span>
        )}
      </span>
      {spot === 0 ? null : (
        <span class="otl-spot-pick">
          <strong>{ordinal(spot)}</strong>
          <span>pick of {setup.teams}</span>
        </span>
      )}
    </div>
  );
}

/** One amber button: the draft from an hour before it until it is over, by the Draft page's
 * own rule; before that the draft on its day, else practice. */
function DraftLinks(
  props: BeforeDraftProps & { readonly near: boolean; readonly today: boolean },
): JSX.Element {
  const drafting = props.state.kind === "drafting";
  const { near } = props;
  const follow = props.today ? followHref(props) : null;
  const main = near ? (followHref(props) ?? "/app/") : follow;
  const practice = practiceHref(
    props.platform,
    props.platform === "espn" ? props.espnId : props.leagueId,
  );
  return (
    <div class="otl-draft-links">
      {main === null ? null : (
        <a class="ot-btn" data-kind="primary" href={main}>
          {near ? "Go to your draft" : "Follow this league's draft"}
        </a>
      )}
      {drafting ? null : (
        <a
          class={near ? "ots-asked" : "ot-btn"}
          data-kind={main === null ? "primary" : undefined}
          href={practice}
        >
          Practice in this league
        </a>
      )}
    </div>
  );
}

/** Whose team the card is about: the Sleeper user, or the ESPN team as the Practice page
 * names it, else the league. */
function teamName(props: BeforeDraftProps, day: DraftDay | null): string {
  if (props.platform === "sleeper") return loadChoice(props.storage)?.username ?? "";
  const league = day?.setup.source.kind === "espn" ? day.setup.source.name : undefined;
  return day?.team ?? league ?? "Your team";
}

/** Only while the draft is ahead and has a date. */
function DraftCalendar(
  props: BeforeDraftProps & { readonly day: DraftDay | null },
): JSX.Element | null {
  const { day } = props;
  const start = day?.facts.dateMs ?? null;
  if (day === null || start === null || start <= props.now()) return null;
  const { source } = day.setup;
  if (source.kind === "typed") return null;
  return (
    <AddToCalendar
      name={source.name ?? "Fantasy"}
      league={`${source.kind}-${source.id}`}
      startMs={start}
    />
  );
}

function Lead(props: BeforeDraftProps & { readonly read: Read }): JSX.Element {
  const { read, state, platform } = props;
  const drafting = state.kind === "drafting";
  const today = drafting || daysLeft(read.day, props.now()) === 0;
  const name = teamName(props, read.day);
  const start = read.day?.facts.dateMs ?? null;
  const at = useCountdown(start, drafting, props.now);
  const practicedAt = read.day === null ? undefined : practiced(props, read.day);
  return (
    <section class="ots-card otl-topcard otl-draft-lead" aria-labelledby="otl-draft-title">
      <h2 id="otl-draft-title" data-page-heading>
        {headline(props, read.day, at)}
      </h2>
      <p class="otl-draft-date">{dateLine(props, read.day)}</p>
      {drafting ? null : <DraftCalendar {...props} day={read.day} />}
      {read.day === null ? null : <MySpot setup={read.day.setup} name={name} />}
      <DraftLinks {...props} near={isNear(at.kind)} today={today} />
      {drafting && platform === "espn" ? (
        <p>Open the draft room on your computer with the extension on.</p>
      ) : null}
      {drafting || practicedAt === undefined ? null : (
        <p class="otl-league-meta">You last practiced {ago(practicedAt, props.now())}.</p>
      )}
    </section>
  );
}

function followHref(props: BeforeDraftProps): string | null {
  const { state, platform } = props;
  if (platform === "espn" || state.draftId === null) return null;
  return `/app/?${new URLSearchParams({ draft: state.draftId })}`;
}

function practiced(props: BeforeDraftProps, day: DraftDay): number | undefined {
  return loadReady(props.storage).practiced[leagueKey(day.setup.source) ?? ""];
}

/** The rows under the list with nothing to tick: what the night itself takes. */
function nights(props: BeforeDraftProps, day: DraftDay | null): readonly Also[] {
  if (props.platform === "espn") {
    return [
      {
        icon: "timer",
        name: "On draft night",
        text: "Open the draft room on your computer with the extension on. The advice appears by itself.",
      },
    ];
  }
  const follow = followHref(props);
  if (follow === null || daysLeft(day, props.now()) === 0) return [];
  return [
    {
      icon: "timer",
      name: "Follow this league's draft",
      text: "On draft night, open it here. It tells you who to take.",
      href: follow,
    },
  ];
}

/** What is left before the night: the same list as the Draft page and the Board. */
function Todos(props: BeforeDraftProps & { readonly day: DraftDay | null }): JSX.Element | null {
  const { storage, platform, fetch, serverUrl, token, day } = props;
  const id = platform === "espn" ? props.espnId : props.leagueId;
  if (id === null) return null;
  return (
    <LeftToDo
      storage={storage}
      league={`${platform}:${id}`}
      spot={day?.setup.slot}
      read={() => readDraftReadings(fetch, serverUrl, token, `${platform}:${id}`)}
      onBoard={() => location.assign(READY_HREF)}
      also={nights(props, day)}
      now={props.now()}
    />
  );
}

/** Whose first rounds can be played out: a redraft snake or linear draft of a Sleeper or
 * ESPN league; with no order set, the person's spot comes from what they chose, or none. */
function playable(props: BeforeDraftProps, day: DraftDay | null): Asked | null {
  const { platform, leagueId, espnId, storage } = props;
  if (day === null || platform === "yahoo") return null;
  const { setup } = day;
  if (setup.auction || setup.formatName === "dynasty" || setup.rookie !== undefined) return null;
  const id = platform === "espn" ? espnId : leagueId;
  if (id === null) return null;
  const user = loadChoice(storage)?.username ?? "";
  const teams = setup.leagueTeams ?? setup.teams;
  return { platform, leagueId: id, user, spot: setup.slot, teams };
}

/** The card asking for the first rounds, where they can be played. */
function Rounds(props: BeforeDraftProps & { readonly day: DraftDay | null }): JSX.Element | null {
  const { serverUrl, fetch, token } = props;
  const asked = playable(props, props.day);
  if (asked === null) return null;
  return (
    <FirstRounds
      key={`${asked.platform}:${asked.leagueId}`}
      client={{ fetch: fetch as PracticeFetch, baseUrl: serverUrl, token }}
      asked={asked}
    />
  );
}

export function BeforeDraft(props: BeforeDraftProps): JSX.Element {
  const read = useDraftDay(props);
  if (read.waiting) {
    return (
      <div class="ots-loading">
        <span class="ots-skel" aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
        <p role="status" data-loading tabIndex={-1}>
          Reading your draft…
        </p>
      </div>
    );
  }
  const drafting = props.state.kind === "drafting";
  return (
    <div class="otl-predraft" data-cols={read.day === null ? undefined : ""}>
      <Lead {...props} read={read} />
      {read.day === null || drafting ? null : <AroundPickCard {...props} day={read.day} />}
      {drafting ? null : <Todos {...props} day={read.day} />}
      {drafting ? null : <Rounds {...props} day={read.day} />}
    </div>
  );
}

const OPENS: Readonly<Record<string, { readonly heading: string; readonly then: string }>> = {
  lineup: {
    heading: "Your lineup opens after your draft",
    then: "Then it shows who to start each week.",
  },
  waivers: {
    heading: "Waivers open after your draft",
    then: "Then they show who to pick up.",
  },
  trade: {
    heading: "Trades open after your draft",
    then: "Then you can check an offer before you send it.",
  },
};

/** How far off the draft is, and its date on a line of its own when there is one. */
function When(props: BeforeDraftProps & { readonly day: Dated | null }): JSX.Element {
  const { day, state, platform } = props;
  if (state.kind === "pre-draft" && day !== null) {
    if (daysLeft(day, props.now()) !== null) {
      return (
        <>
          {inWords(props, day)}
          <br />
          {dateLine(props, day)}
        </>
      );
    }
    const site = platform === "espn" ? "ESPN" : "Sleeper";
    const none = day.facts.dateMs === null;
    return <>{none ? `Your draft has no date on ${site} yet.` : dateLine(props, day)}</>;
  }
  return <>{inWords(props, day)}.</>;
}

function keptDay(props: BeforeDraftProps): Dated | null {
  const id = props.platform === "espn" ? props.espnId : props.leagueId;
  const facts = loadReady(props.storage).facts[`${props.platform}:${id}`];
  return facts === undefined ? null : { facts };
}

/** Lineup, Waivers and Trades until the draft: when they open, and the way to the draft. */
export function BeforeDraftTab(props: BeforeDraftProps): JSX.Element {
  const { onOpenTab, tab } = props;
  const read = useDraftDay(props);
  // The date kept from the last read stands until this one is in.
  const kept = keptDay(props);
  const day = read.day ?? kept;
  const opens = OPENS[tab] ?? { heading: "This page opens after your draft", then: "" };
  const home =
    onOpenTab === undefined
      ? null
      : { label: "Go to your draft", onClick: () => onOpenTab("week") };
  return (
    <Empty
      heading={opens.heading}
      headingId="otl-draft-title"
      {...(home === null ? {} : { action: home })}
    >
      {read.waiting && day === null ? "Reading when your draft is…" : <When {...props} day={day} />}
      <br />
      {opens.then}
    </Empty>
  );
}
