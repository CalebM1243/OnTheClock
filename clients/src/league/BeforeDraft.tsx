/**
 * What a league that hasn't played week 1 shows in place of its tabs: the person's own draft.
 * When it is, which spot is theirs, one button (practice in this league; the draft itself
 * once it is on or today), the players who usually go around their pick, and what is left
 * to do before the night. Until the league's own numbers are read, or when they can't be,
 * the page says only what is known: the draft hasn't happened.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { BoardPlayer } from "../core/api.gen";
import { ordinal } from "../core/format";
import { Icon, type IconName } from "../site/Icon";
import { TeamDisc } from "../site/TeamDisc";
import { describeSetup, type LeagueSetup } from "../site/league-setup";
import { ago, dateWords, daysBetween, leagueKey, loadReady, readyList } from "../site/ready";
import { PlayerCell } from "../ui/PlayerPic";
import { loadAroundPick, loadDraftDay, SHOWN, type DraftDay } from "./draft-day";
import { STATE_TIMEOUT_MS, type LeagueState } from "./draft-state";
import { loadChoice, oldReadText } from "./load";
import type { TabProps } from "./types";

type Waiting = Extract<LeagueState, { kind: "pre-draft" | "drafting" }>;

export interface BeforeDraftProps extends Pick<
  TabProps,
  "serverUrl" | "storage" | "fetch" | "token" | "platform" | "now"
> {
  readonly state: Waiting;
  readonly leagueId: string | null;
  readonly espnId: string | null;
}

/** Where "Practice in this league" goes: Practice opens on the league (a Sleeper one as
 * `?league=`, an ESPN one as `?espn=`). */
function practiceHref(props: BeforeDraftProps): string {
  const id = props.platform === "espn" ? props.espnId : props.leagueId;
  if (id === null) return "/app/practice/";
  return `/app/practice/?${new URLSearchParams({ [props.platform === "espn" ? "espn" : "league"]: id })}`;
}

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
function daysLeft(day: DraftDay | null, now: number): number | null {
  const date = day?.facts.dateMs ?? null;
  if (date === null) return null;
  const days = daysBetween(now, date);
  return days < 0 ? null : days;
}

function headline(props: BeforeDraftProps, day: DraftDay | null): string {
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

function dateLine(props: BeforeDraftProps, day: DraftDay | null): string {
  if (props.state.kind === "drafting") return "Handcuff can help while it runs.";
  const site = props.platform === "espn" ? "ESPN" : "Sleeper";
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
      <TeamDisc team={spot || 1} name={name} mine size="l" />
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

/** One amber button: the draft on its day, practice before it. */
function DraftLinks(
  props: BeforeDraftProps & { readonly drafting: boolean; readonly today: boolean },
): JSX.Element {
  const follow = props.today ? followHref(props) : null;
  return (
    <div class="otl-draft-links">
      {follow === null ? null : (
        <a class="ot-btn" data-kind="primary" href={follow}>
          Follow this league's draft
        </a>
      )}
      {props.drafting ? null : (
        <a
          class="ot-btn"
          data-kind={follow === null ? "primary" : undefined}
          href={practiceHref(props)}
        >
          Practice in this league
        </a>
      )}
    </div>
  );
}

function Lead(props: BeforeDraftProps & { readonly read: Read }): JSX.Element {
  const { read, state, platform } = props;
  const drafting = state.kind === "drafting";
  const today = drafting || daysLeft(read.day, props.now()) === 0;
  const name =
    platform === "sleeper"
      ? (loadChoice(props.storage)?.username ?? "")
      : read.day?.setup.source.kind === "espn"
        ? (read.day.setup.source.name ?? "Your team")
        : "Your team";
  const practicedAt = read.day === null ? undefined : practiced(props, read.day);
  return (
    <section class="ots-card otl-topcard otl-draft-lead" aria-labelledby="otl-draft-title">
      <h2 id="otl-draft-title" data-page-heading>
        {headline(props, read.day)}
      </h2>
      <p class="otl-draft-date">{dateLine(props, read.day)}</p>
      {read.day === null ? null : <MySpot setup={read.day.setup} name={name} />}
      <DraftLinks {...props} drafting={drafting} today={today} />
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

/** The players who usually go around the person's first pick (who goes first while no order
 * is set; the league's best in an auction). */
function AroundPick(props: BeforeDraftProps & { readonly day: DraftDay }): JSX.Element | null {
  const { day, fetch, serverUrl, token } = props;
  const [players, setPlayers] = useState<readonly BoardPlayer[] | null>(null);
  useEffect(() => {
    let live = true;
    void loadAroundPick({ fetch, serverUrl, token }, day.setup).then((found) => {
      if (live) setPlayers(found);
    });
    return () => {
      live = false;
    };
  }, [day, fetch, serverUrl, token]);
  if (players !== null && players.length === 0) return null;
  const { auction, slot } = day.setup;
  return (
    <section class="ots-card otl-around" aria-labelledby="otl-around-title">
      <h2 id="otl-around-title">
        {auction
          ? "The top players in your scoring"
          : slot === 0
            ? "Who usually goes first"
            : "Who usually goes around your pick"}
      </h2>
      {players === null ? (
        <span class="ots-skel" aria-hidden="true">
          {Array.from({ length: SHOWN }, (_, i) => (
            <i key={i} />
          ))}
        </span>
      ) : (
        <ul>
          {players.map((player) => (
            <li key={player.playerId}>
              <PlayerCell player={player} source="sleeper" />
              {auction || player.adp === null ? null : (
                <span class="otl-usual">
                  <strong>{ordinal(Math.max(1, Math.round(player.adp)))}</strong>
                  <span>usual pick</span>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      <a class="otl-around-all" href="/app/board/">
        See every player, ranked for your league
        <Icon name="chevron-right" />
      </a>
    </section>
  );
}

interface Todo {
  readonly icon: IconName;
  readonly name: string;
  readonly text: string;
  readonly href?: string;
}

/** What is left before the night, beside the button in the lead card. */
function todos(props: BeforeDraftProps, day: DraftDay | null): readonly Todo[] {
  const follow = followHref(props);
  const today = daysLeft(day, props.now()) === 0;
  const sheet = day === null ? undefined : sheetOf(props, day);
  return [
    {
      icon: "list-ordered",
      name: "Look over the players",
      text: "Mark the ones you want and the ones you don't",
      href: "/app/board/",
    },
    {
      icon: "printer",
      name:
        sheet?.link?.label === "Print again"
          ? "Print the cheat sheet again"
          : "Print a cheat sheet",
      text:
        sheet === undefined || sheet.link?.label === "Make the sheet"
          ? "Your league's list on paper, just in case"
          : sheet.text,
      href: "/app/cheatsheet/",
    },
    ...(props.platform === "espn"
      ? [
          {
            icon: "timer",
            name: "On draft night",
            text: "Open the draft room on your computer with the extension on. The advice appears by itself.",
          } as const,
        ]
      : follow === null || today
        ? []
        : [
            {
              icon: "timer",
              name: "Follow this league's draft",
              text: "On draft night, open it here. It tells you who to take.",
              href: follow,
            } as const,
          ]),
  ];
}

/** What the "Get ready" list says of the printed sheet. */
function sheetOf(props: BeforeDraftProps, day: DraftDay) {
  const key = leagueKey(day.setup.source);
  if (key === null) return undefined;
  const store = loadReady(props.storage);
  return readyList({
    setup: day.setup,
    facts: day.facts,
    printed: store.printed[key],
    practicedAt: store.practiced[key],
    now: props.now(),
  }).items.at(-1);
}

function Todos(props: BeforeDraftProps & { readonly day: DraftDay | null }): JSX.Element {
  return (
    <section class="ots-card otl-todos" aria-labelledby="otl-todos-title">
      <h2 id="otl-todos-title">Before draft night</h2>
      <ul>
        {todos(props, props.day).map((todo, index) => (
          <li key={todo.name}>
            <span class="otl-give-icon">
              <Icon name={todo.icon} />
            </span>
            <span class="otl-give-words">
              {todo.href === undefined ? (
                <strong>{todo.name}</strong>
              ) : (
                <a href={todo.href} aria-describedby={`otl-todo-${index}`}>
                  {todo.name}
                </a>
              )}
              <span id={`otl-todo-${index}`}>{todo.text}</span>
            </span>
            {todo.href === undefined ? null : <Icon name="chevron-right" />}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function BeforeDraft(props: BeforeDraftProps): JSX.Element {
  const read = useDraftDay(props);
  if (read.waiting) {
    return (
      <div class="ots-loading" data-loading>
        <span class="ots-skel" aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
        <p role="status">Reading your draft…</p>
      </div>
    );
  }
  const drafting = props.state.kind === "drafting";
  return (
    <div class="otl-predraft" data-cols={read.day === null ? undefined : ""}>
      <Lead {...props} read={read} />
      {read.day === null || drafting ? null : <AroundPick {...props} day={read.day} />}
      {drafting ? null : <Todos {...props} day={read.day} />}
    </div>
  );
}
