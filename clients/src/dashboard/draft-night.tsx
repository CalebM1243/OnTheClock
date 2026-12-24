/**
 * The top of the Draft page: the drafts that are next for the person's Sleeper leagues
 * (soonest first), and the "Get ready" line about the first of them. Without a saved
 * username, or when the list can't be read, it is the league chosen on the League page.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { wasRead, type SleeperLeagueRead } from "../league/draft-state";
import type { LoadedUserLeagues } from "../league/load";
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

/** The next drafts of the saved username's leagues; null when there is no list. */
function useNextDrafts(props: DraftNightProps): readonly NextDraft[] | null | undefined {
  const { leagueUser, loadLeagues, token, ready } = props;
  const read =
    leagueUser !== null && loadLeagues !== undefined && ready
      ? () =>
          loadLeagues(leagueUser, token).then((got) =>
            got.kind === "ok" ? nextDrafts(got.leagues, Date.now()) : null,
          )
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
}): JSX.Element {
  const now = Date.now();
  return (
    <div class="otd-next">
      {props.drafts.map((draft) => (
        <button
          key={draft.leagueId}
          type="button"
          class="otd-follow-league"
          onClick={() => props.onFollow(draft.draftId, draft.leagueId)}
        >
          Follow {draft.name}'s draft
          <small>{draftWhen(draft, now)}</small>
        </button>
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
  readonly line: JSX.Element;
  readonly actions: JSX.Element | null;
} {
  const drafts = useNextDrafts(props);
  const chosen = useChosen(props);
  const some = drafts !== null && drafts !== undefined && drafts.length > 0;
  return {
    line: <Line page={props} drafts={drafts ?? []} />,
    actions: some ? (
      <NextButtons drafts={drafts} onFollow={props.onFollow} />
    ) : drafts === undefined ? null : (
      <ChosenButton page={props} chosen={chosen} />
    ),
  };
}

export const DRAFT_NIGHT_CSS = `
.otd-next { display: flex; flex-direction: column; gap: 12px; }
.otd-setup .otd-next button { height: auto; min-height: 56px; padding: 8px 14px; overflow-wrap: anywhere; }
.otd-next button small { display: block; color: inherit; font-weight: 400; }
.otd-setup .otd-next button + button,
.otd-setup:has(.otd-espn h2) .otd-next button { background: var(--ot-raised); color: var(--ot-text); border: 1px solid var(--ot-line-strong); }
`;
