/**
 * The top of the Draft page: the drafts that are next for the person's Sleeper leagues
 * (soonest first), and the "Get ready" line about the first of them. Without a saved
 * username, or when the list can't be read, it is the league chosen on the League page.
 */
import { Fragment, type JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { SleeperUserLeague } from "../core/api.gen";
import { wasRead, type SleeperLeagueRead } from "../league/draft-state";
import {
  ESPN_CHOICE_KEY,
  loadPlatform,
  type LoadedLeagues,
  type LoadedUserLeagues,
} from "../league/load";
import { goToLeague, NewSeason } from "../league/NewSeason";
import { findRenewal, type Renewal } from "../league/renewal";
import { GetReadyLineLater } from "../site/GetReadyLine";
import type { ReadLeague } from "./league-draft";
import { draftWhen, nextDrafts, type NextDraft } from "./next-drafts";
import type { TextStore } from "./remembered";

export type LoadLeagues = (username: string, token: string) => Promise<LoadedUserLeagues>;

export interface DraftNightProps {
  readonly storage: TextStore;
  readonly token: string;
  /** Signed in, or a key that can be sent. */
  readonly ready: boolean;
  /** The Sleeper league chosen on the League page, if any. */
  readonly leagueId: string | null;
  /** The Sleeper username saved with it. */
  readonly leagueUser: string | null;
  readonly readLeague: ReadLeague | undefined;
  readonly loadLeagues: LoadLeagues | undefined;
  readonly onFollow: (draftId: string, leagueId: string) => void;
  /** Reads what the server kept of the person's ESPN leagues. */
  readonly loadEspn?: ((token: string) => Promise<LoadedLeagues>) | undefined;
  /** After this year's league was chosen: the page starts again with it. */
  readonly onRenewed?: () => void;
  /** The chosen league's draft is over: its number doesn't belong in the box. */
  readonly onFinished?: (draftId: string) => void;
}

/** A read's answer: `undefined` while it is on its way, `null` when there is none. */
function useAnswer<T>(
  read: (() => Promise<T | null>) | null,
  again: readonly unknown[],
): T | null | undefined {
  const [found, setFound] = useState<{ value: T | null } | null>(null);
  useEffect(() => {
    setFound(null);
    if (read === null) return undefined;
    let live = true;
    read().then(
      (value) => {
        if (live) setFound({ value });
      },
      () => {
        if (live) setFound({ value: null });
      },
    );
    return () => {
      live = false;
    };
  }, again);
  if (read === null) return null;
  return found === null ? undefined : found.value;
}

/** The saved username's leagues this season; null when there is no list. */
function useLeagueList(props: DraftNightProps): readonly SleeperUserLeague[] | null | undefined {
  const { leagueUser, loadLeagues, token, ready } = props;
  const read =
    leagueUser !== null && loadLeagues !== undefined && ready
      ? () => loadLeagues(leagueUser, token).then((got) => (got.kind === "ok" ? got.leagues : null))
      : null;
  return useAnswer(read, [leagueUser, loadLeagues, token, ready]);
}

/** The chosen league's state. */
function useChosen(props: DraftNightProps): SleeperLeagueRead | null | undefined {
  const { leagueId, readLeague, token, ready } = props;
  const read =
    leagueId !== null && readLeague !== undefined && ready
      ? () => readLeague(leagueId, token).then((got) => (wasRead(got) ? got : null))
      : null;
  return useAnswer(read, [leagueId, readLeague, token, ready]);
}

/** How far the league the person is on has got, once its draft is behind it. */
type Done = "drafted" | "over";

interface Finished {
  /** `sleeper:123` or `espn:456`, the key "Get ready" keeps its facts under. */
  readonly key: string;
  readonly done: Done;
  readonly draftId?: string;
}

/** The chosen ESPN league's state, when ESPN is the platform on the League page. */
function useEspnDone(props: DraftNightProps): Finished | null | undefined {
  const { storage, loadEspn, token, ready } = props;
  const read =
    loadEspn !== undefined && ready && loadPlatform(storage) === "espn"
      ? () =>
          loadEspn(token).then((got): Finished | null => {
            if (got.kind !== "ok") return null;
            const chosen = storage.getItem(ESPN_CHOICE_KEY);
            const shown = got.leagues.find((l) => l.leagueId === chosen) ?? got.leagues[0];
            if (shown === undefined) return null;
            const done = shown.seasonOver ? "over" : shown.drafted === true ? "drafted" : null;
            return done === null ? null : { key: `espn:${shown.leagueId}`, done };
          })
      : null;
  return useAnswer(read, [loadEspn, token, ready]);
}

/** The league the person is on, when its draft is behind it; `undefined` while being read. */
function useFinished(
  props: DraftNightProps,
  chosen: SleeperLeagueRead | null | undefined,
): Finished | null | undefined {
  const espn = useEspnDone(props);
  if (loadPlatform(props.storage) === "espn") return espn;
  if (chosen === undefined) return undefined;
  const kind = chosen?.state.kind;
  if (props.leagueId === null || (kind !== "drafted" && kind !== "over")) return null;
  // A keeper or dynasty league before its draft: the tabs work, the draft isn't done.
  if (chosen?.draftToCome === true) return null;
  return {
    key: `sleeper:${props.leagueId}`,
    done: kind,
    ...(chosen?.draftedId === undefined ? {} : { draftId: chosen.draftedId }),
  };
}

/** Keep that the league has drafted, so no page counts down to it again. */
function useRememberDrafted(props: DraftNightProps, finished: Finished | null | undefined) {
  const { storage, onFinished } = props;
  useEffect(() => {
    if (finished === null || finished === undefined) return;
    if (finished.draftId !== undefined) onFinished?.(finished.draftId);
    const { key } = finished;
    void import("../site/ready").then((ready) => {
      const was = ready.loadReady(storage).facts[key];
      ready.rememberFacts(storage, key, {
        dateMs: was?.dateMs ?? null,
        readAt: Date.now(),
        drafted: true,
      });
    });
  }, [finished?.key, finished?.done, finished?.draftId]);
}

function DoneCard(props: {
  readonly done: Done;
  /** This year's league is offered: it is the next thing to do. */
  readonly renewed: boolean;
}): JSX.Element {
  const over = props.done === "over";
  return (
    <div class="otd-done">
      {props.renewed ? null : (
        <p>
          <strong>{over ? "This season is over" : "Your draft is done"}</strong>
        </p>
      )}
      <a
        class="ot-btn"
        data-kind={props.renewed ? undefined : "primary"}
        href={over ? "/app/league/#recap" : "/app/league/"}
      >
        {over ? "See the season recap" : "See your week"}
      </a>
    </div>
  );
}

/** This year's league, when the chosen Sleeper one is over. */
function renewalOf(
  props: DraftNightProps,
  chosen: SleeperLeagueRead | null | undefined,
  list: readonly SleeperUserLeague[] | null | undefined,
): Renewal | null {
  if (chosen?.state.kind !== "over" || props.leagueId === null || !list) return null;
  if (loadPlatform(props.storage) === "espn") return null;
  return findRenewal(list, {
    leagueId: props.leagueId,
    name: chosen.name,
    teams: chosen.teams ?? null,
  });
}

function NewSeasonCard(props: {
  readonly page: DraftNightProps;
  readonly found: Renewal;
  readonly name: string | null;
  readonly plain: boolean;
}): JSX.Element {
  const { storage, leagueUser, onRenewed } = props.page;
  return (
    <NewSeason
      found={props.found}
      name={props.name}
      plain={props.plain}
      listHref="/app/league/"
      onGo={(league) =>
        goToLeague(storage, leagueUser ?? "", league, onRenewed ?? (() => location.reload()))
      }
    />
  );
}

/** Make `draft`'s league the one the Board shows, then open the Board. */
function openBoard(props: DraftNightProps, draft: NextDraft): void {
  const { storage, leagueUser } = props;
  void import("../site/league-link").then((link) => {
    if (leagueUser !== null) {
      link.rememberSleeper(storage, {
        leagueId: draft.leagueId,
        username: leagueUser,
        name: draft.name,
      });
      link.rememberPlatform(storage, "sleeper");
    }
    location.assign("/app/board/");
  });
}

function Line(props: {
  readonly page: DraftNightProps;
  readonly drafts: readonly NextDraft[];
}): JSX.Element {
  const [first] = props.drafts;
  const { storage, leagueId } = props.page;
  if (first === undefined || first.leagueId === leagueId) {
    const name = props.drafts.length > 1 ? first?.name : undefined;
    return <GetReadyLineLater storage={storage} {...(name === undefined ? {} : { name })} />;
  }
  return (
    <p class="ots-ready-line">
      <a
        href="/app/board/"
        onClick={(event) => {
          event.preventDefault();
          openBoard(props.page, first);
        }}
      >
        Get ready for {first.name}'s draft
      </a>
      {" · open the Board to check your league"}
    </p>
  );
}

function NextButtons(props: {
  readonly drafts: readonly NextDraft[];
  readonly onFollow: (draftId: string, leagueId: string) => void;
  /** Sits directly under the first (amber) button. */
  readonly under: JSX.Element;
}): JSX.Element {
  const now = Date.now();
  return (
    <div class="otd-next">
      {props.drafts.map((draft, i) => (
        <Fragment key={draft.leagueId}>
          <button
            type="button"
            class="otd-follow-league"
            onClick={() => props.onFollow(draft.draftId, draft.leagueId)}
          >
            Follow {draft.name}'s draft
            <small>{draftWhen(draft, now)}</small>
          </button>
          {i === 0 ? props.under : null}
        </Fragment>
      ))}
    </div>
  );
}

/** Today's one button, for when there is no list: the chosen league, not yet drafted. */
function ChosenButton(props: {
  readonly page: DraftNightProps;
  readonly chosen: SleeperLeagueRead | null | undefined;
}): JSX.Element | null {
  const { leagueId, onFollow } = props.page;
  const state = props.chosen?.state;
  if (leagueId === null || state === undefined) return null;
  if (state.kind === "drafted" || state.kind === "over" || state.draftId === null) return null;
  const draftId = state.draftId;
  return (
    <button type="button" class="otd-follow-league" onClick={() => onFollow(draftId, leagueId)}>
      Follow {props.chosen?.name ?? "your league"}'s draft
    </button>
  );
}

/** The two parts of the top of the page; other things (ESPN's drafts) go between. */
export function useDraftNight(props: DraftNightProps): {
  readonly line: JSX.Element | null;
  readonly actions: JSX.Element | null;
} {
  const list = useLeagueList(props);
  const chosen = useChosen(props);
  const finished = useFinished(props, chosen);
  useRememberDrafted(props, finished);
  const found = renewalOf(props, chosen, list);
  const renewed = (plain: boolean): JSX.Element | null =>
    found === null ? null : (
      <NewSeasonCard page={props} found={found} name={chosen?.name ?? null} plain={plain} />
    );
  const drafts = list === undefined || list === null ? [] : nextDrafts(list, Date.now());
  // A draft still to come goes first, whatever has happened in another league.
  if (drafts.length > 0) {
    return {
      line: null,
      actions: (
        <>
          <NextButtons
            drafts={drafts}
            onFollow={props.onFollow}
            under={<Line page={props} drafts={drafts} />}
          />
          {renewed(true)}
        </>
      ),
    };
  }
  // Nothing is said of the draft until it is known whether it has happened.
  if (list === undefined || finished === undefined) return { line: null, actions: null };
  if (finished !== null) {
    return {
      line: null,
      actions: (
        <>
          {renewed(false)}
          <DoneCard done={finished.done} renewed={found?.kind === "found"} />
        </>
      ),
    };
  }
  return {
    line: <Line page={props} drafts={[]} />,
    actions: <ChosenButton page={props} chosen={chosen} />,
  };
}

export const DRAFT_NIGHT_CSS = `
.otd-next { display: flex; flex-direction: column; gap: 12px; }
.otd-setup .otd-next button { height: auto; min-height: 56px; padding: 8px 14px; overflow-wrap: anywhere; }
.otd-next button small { display: block; color: inherit; font-weight: 400; font-size: var(--ot-text-sm); }
.otd-next .ots-ready-line { margin: -4px 0 0; font-size: var(--ot-text-sm); }
.otd-setup .otd-next button ~ button,
.otd-setup:has(.otd-espn h2) .otd-next button { background: var(--ot-raised); color: var(--ot-text); border: 1px solid var(--ot-line-strong); }
.otd-setup .ots-new-season button:not([data-kind]),
.otd-setup:has(.otd-done, .ots-new-season) button[type="submit"] { background: var(--ot-raised); color: var(--ot-text); border: 1px solid var(--ot-line-strong); }
.otd-done { display: flex; flex-direction: column; gap: 8px; }
.otd-done p, .ots-new-season p { margin: 0; color: var(--ot-text); font-size: var(--ot-text-lg); line-height: 1.3; }
.ots-new-season { display: flex; flex-direction: column; gap: 8px; }
.otd-done .ot-btn { min-height: 50px; font-size: var(--ot-text-base); font-weight: 700; text-decoration: none; }
`;
