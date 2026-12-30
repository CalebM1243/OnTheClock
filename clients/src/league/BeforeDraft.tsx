/**
 * What the first tab shows until the league has drafted. The Draft page owns the person's
 * own draft (#3152): here it is one row that opens it, then the league's own things and who
 * picks where. Lineup, Waivers and Trades say when they open and lead to the Draft page
 * (`BeforeDraftTab`). Until the league's numbers are read, or when they can't be, the page
 * says only what is known: the draft hasn't happened.
 */
import { practiceHref } from "../site/practice-link";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { ordinal } from "../core/format";
import { isNear, useCountdown, type Countdown } from "../dashboard/countdown";
import { Empty } from "../site/Empty";
import { Icon } from "../site/Icon";
import { espnKindKey, isDynasty, keepsPlayers } from "../site/league-kind";
import { dateWords, daysBetween, loadReady } from "../site/ready";
import { ONE_SEASON, useLinesNow } from "./more-facts";
import { meta } from "./more-meta";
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
        <a class="ots-asked" href={practice}>
          Practice this draft
        </a>
      )}
    </div>
  );
}

/** The person's spot, as the row says it: ", you pick 3rd", or that no order is set; "" for
 * an auction, and until the league is read. */
function spotWords(day: DraftDay | null): string {
  const setup = day?.setup;
  if (setup === undefined || setup.auction) return "";
  return setup.slot ? `, you pick ${ordinal(setup.slot)}` : ", order not set yet";
}

/** One row about the draft, which opens the Draft page; from an hour before it, the way in. */
function Lead(props: BeforeDraftProps & { readonly read: Read }): JSX.Element {
  const { read, state, platform } = props;
  const drafting = state.kind === "drafting";
  const today = drafting || daysLeft(read.day, props.now()) === 0;
  const start = read.day?.facts.dateMs ?? null;
  const at = useCountdown(start, drafting, props.now);
  const near = isNear(at.kind);
  const words = (
    <>
      <h2 id="otl-draft-title" data-page-heading>
        {headline(props, read.day, at)}
        {spotWords(read.day)}
      </h2>
      <p class="otl-draft-date">{dateLine(props, read.day)}</p>
    </>
  );
  return (
    <section class="ots-card otl-topcard otl-draft-lead" aria-labelledby="otl-draft-title">
      {near ? (
        words
      ) : (
        <a class="otl-draft-row" href="/app/">
          <span>{words}</span>
          <Icon name="chevron-right" />
        </a>
      )}
      <DraftLinks {...props} near={near} today={today} />
      {drafting && platform === "espn" ? (
        <p>Open the draft room on your computer with the extension on.</p>
      ) : null}
    </section>
  );
}

function followHref(props: BeforeDraftProps): string | null {
  const { state, platform } = props;
  if (platform === "espn" || state.draftId === null) return null;
  return `/app/?${new URLSearchParams({ draft: state.draftId })}`;
}

/** The league's own things before its draft. */
function Below(props: BeforeDraftProps): JSX.Element {
  const { storage, platform } = props;
  const id = platform === "espn" ? props.espnId : props.leagueId;
  const keeps = id !== null && keepsPlayers(storage, platform === "espn" ? espnKindKey(id) : id);
  const dynasty = platform === "sleeper" && isDynasty(storage, id);
  const oneSeason = useLinesNow(props).history === ONE_SEASON;
  const rows: readonly (readonly [string, string])[] = [
    ["Scouting your leaguemates", "/app/scouting/"],
    ["League rules", "#league-rules"],
    // Everyone stays in a dynasty league: there are no keepers to choose.
    ...(dynasty
      ? ([["Your dynasty roster", `#${meta("roster").id}`]] as const)
      : keeps
        ? ([["Keepers", "/app/keepers/"]] as const)
        : []),
    // Not in the league's first year, once that is known (issue #3217).
    ...(oneSeason ? [] : ([["Last season", "#league-history"]] as const)),
  ];
  return (
    <section class="ots-card otl-before" aria-labelledby="otl-before-title">
      <h2 id="otl-before-title">Before your draft</h2>
      <ul>
        {rows.map(([name, href]) => (
          <li key={href}>
            <a href={href}>
              {name}
              <Icon name="chevron-right" />
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Round 1's names, once the order is set: its script comes only then. */
function Order(props: BeforeDraftProps & { readonly day: DraftDay }): JSX.Element | null {
  const { day, fetch, serverUrl, token, platform, leagueId, espnId } = props;
  const id = platform === "espn" ? espnId : leagueId;
  const { setup } = day;
  const asked = platform !== "yahoo" && id !== null && !setup.auction && setup.slot > 0;
  const [Part, setPart] = useState<(typeof import("./RoundOne"))["RoundOne"] | null>(null);
  useEffect(() => {
    if (!asked) return;
    import("./RoundOne").then(
      (module) => setPart(() => module.RoundOne),
      () => undefined,
    );
  }, [asked]);
  if (Part === null || !asked) return null;
  return (
    <Part
      fetch={fetch}
      serverUrl={serverUrl}
      token={token}
      platform={platform === "espn" ? "espn" : "sleeper"}
      leagueId={id}
      teams={setup.leagueTeams ?? setup.teams}
      slot={setup.slot}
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
    <div class="otl-predraft">
      <Lead {...props} read={read} />
      {drafting ? null : <Below {...props} />}
      {drafting || read.day === null ? null : <Order {...props} day={read.day} />}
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
  const home = onOpenTab === undefined ? null : { label: "Go to your draft", href: "/app/" };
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
