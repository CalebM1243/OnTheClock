/**
 * /app/hindsight/ (#2149): the best team you could have drafted from your spot, had you
 * known how the season would go. Round by round what you took and what you could have
 * had, the points and place, and a picture to share. It is not advice and says so.
 */
import { useEffect, useRef, useState } from "preact/hooks";
import type { FunctionComponent, JSX } from "preact";

import type { HindsightOut, HindsightPickOut, HindsightPlayerOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Loading } from "../league/Loading";
import {
  draftName,
  DraftsBody,
  USER_KEY,
  useDrafts,
  UserForm,
  type Lists,
} from "../rewind/DraftPicker";
import { validUsername, type DraftRef, type RewindFetch } from "../rewind/load";
import { noSeasons, useSeasons } from "../rewind/ready";
import { Empty } from "../site/Empty";
import { Icon } from "../site/Icon";
import { KeyForm } from "../site/KeyForm";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { PlayerCell } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";
import { loadHindsight, type LoadedHindsight } from "./load";
import { headline, marginWords, NOBODY, realWords, totalWords } from "./words";

export interface HindsightProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: RewindFetch;
  /** The page's own query: `?draft=` from the rewind's link. */
  readonly search: string;
}

type Chosen = DraftRef & { readonly name: string };

/** The draft the address names, if it is one: a Sleeper draft id, or with `site=espn` a
 * league's id and its season. */
export function askedDraft(search: string): Chosen | null {
  const query = new URLSearchParams(search);
  const id = query.get("draft") ?? "";
  if (!/^\d{1,25}$/.test(id)) return null;
  const site = query.get("site") === "espn" ? "espn" : "sleeper";
  const season = query.get("season") ?? "";
  if (site === "espn" && !/^\d{4}$/.test(season)) return null;
  return { site, draftId: id, season, name: "Your draft" };
}

type Sheet = FunctionComponent<{ readonly best: HindsightOut; readonly onClose: () => void }>;

/** "Share". The picture's code is fetched at the first press. */
function Share({ best }: { readonly best: HindsightOut }): JSX.Element {
  const [open, setOpen] = useState<Sheet | null>(null);
  const [failed, setFailed] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  // Back to the button once the sheet is gone (Safari gives a tapped button no focus).
  useEffect(() => {
    if (wasOpen.current && open === null) button.current?.focus();
    wasOpen.current = open !== null;
  }, [open]);
  const press = (): void => {
    setFailed(false);
    import("./share").then(
      (found) => setOpen(() => found.HindsightSheet),
      () => setFailed(true),
    );
  };
  const Open = open;
  return (
    <>
      <button ref={button} type="button" class="ot-btn otbd-share" onClick={press}>
        <Icon name="share" />
        Share
      </button>
      {failed && (
        <p class="otd-problem" role="alert">
          The picture didn't load. Try again.
        </p>
      )}
      {Open !== null && <Open best={best} onClose={() => setOpen(null)} />}
    </>
  );
}

function Player(props: { readonly who: string; readonly player: HindsightPlayerOut }): JSX.Element {
  const { player } = props;
  return (
    <div class="otbd-player">
      <span class="otbd-who">{props.who}</span>
      <PlayerCell player={{ ...player, team: player.nflTeam }} source="sleeper" size="s" />
      <span class="otbd-pts">{player.seasonPoints.toFixed(1)} pts</span>
    </div>
  );
}

function Pick({ pick }: { readonly pick: HindsightPickOut }): JSX.Element {
  const same = pick.real.playerId === pick.best.playerId;
  const one = pick.kept ? "You kept" : "You took the right one";
  return (
    <li>
      <p class="otbd-when">
        Round {pick.round}, pick {pick.pickNo}
      </p>
      {same ? (
        <Player who={one} player={pick.best} />
      ) : (
        <>
          <Player who="You took" player={pick.real} />
          <Player who="You could have had" player={pick.best} />
        </>
      )}
    </li>
  );
}

function Best({
  best,
}: {
  readonly best: HindsightOut & { readonly notes?: readonly string[] };
}): JSX.Element {
  return (
    <>
      <section class="ots-card otbd-summary" aria-labelledby="otbd-summary-title">
        <h2 id="otbd-summary-title">{headline(best)}</h2>
        <p>
          {totalWords(best)}, {marginWords(best)}.
        </p>
        <p class="ots-meaning">{realWords(best)}</p>
        <p class="ots-meaning">{NOBODY} The others' picks stay as they were.</p>
        {best.notes?.map((line) => (
          <p key={line} class="ots-meaning">
            {line}
          </p>
        ))}
        <Share best={best} />
      </section>
      <section class="ots-card" aria-labelledby="otbd-picks-title">
        <h2 id="otbd-picks-title">Round by round</h2>
        <ol class="otbd-picks">
          {best.picks.map((pick) => (
            <Pick key={pick.pickNo} pick={pick} />
          ))}
        </ol>
      </section>
    </>
  );
}

function Panel(
  props: HindsightProps & {
    readonly token: string;
    readonly user: string;
    readonly draft: Chosen;
    readonly onKey: (key: string) => void;
    readonly onBack: () => void;
  },
): JSX.Element {
  const { fetch, serverUrl, token, user, draft } = props;
  const [loaded, setLoaded] = useState<LoadedHindsight | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadHindsight(fetch, serverUrl, token, draft, user).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, user, draft, attempt]);
  return (
    <>
      <button type="button" class="otbd-back" onClick={props.onBack}>
        ← All my drafts
      </button>
      {loaded === null ? (
        <Loading>{`Looking for the best team in ${draft.name}…`}</Loading>
      ) : loaded.kind === "needs-key" ? (
        <KeyForm wrongKey={loaded.wrongKey} onKey={props.onKey} />
      ) : loaded.kind === "problem" ? (
        <Problem
          page
          what="your best draft"
          message={loaded.message}
          onRetry={() => setAttempt((n) => n + 1)}
        />
      ) : (
        <Best best={loaded.best} />
      )}
    </>
  );
}

/** Whose drafts, then which one. */
function Choose(props: {
  readonly user: string;
  readonly lists: Lists;
  readonly onUser: (user: string) => void;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
  readonly onPick: (draft: Chosen) => void;
}): JSX.Element {
  return (
    <>
      <section class="ots-card">
        <UserForm user={props.user} onChoose={props.onUser} />
      </section>
      <DraftsBody
        lists={props.lists}
        user={props.user}
        onKey={props.onKey}
        onRetry={props.onRetry}
        onPick={(draft) => {
          const { site, draftId, season } = draft;
          props.onPick({ site, draftId, season, name: draftName(draft) });
        }}
      />
    </>
  );
}

/** A Sleeper draft needs a username; an ESPN league's is the account's own. */
const shownDraft = (chosen: Chosen | null, user: string): Chosen | null =>
  chosen !== null && (chosen.site === "espn" || user !== "") ? chosen : null;

export function HindsightApp(props: HindsightProps): JSX.Element {
  const { storage, fetch, serverUrl } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [user, setUser] = useState(() => {
    const kept = storage.getItem(USER_KEY) ?? "";
    return validUsername(kept) ? kept : "";
  });
  const [chosen, setChosen] = useState<Chosen | null>(() => askedDraft(props.search));
  const [attempt, setAttempt] = useState(0);
  const seasons = useSeasons(fetch, serverUrl, token);
  const none = noSeasons(seasons);
  const ready = seasons !== null && seasons.kind !== "needs-key" && !none;
  const lists = useDrafts(props, token, user, ready && chosen === null, attempt);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  const choose = (name: string): void => {
    storage.setItem(USER_KEY, name);
    setChosen(null);
    setUser(name);
    setAttempt((n) => n + 1);
  };
  if (useSignedOut(token, seasons?.kind === "needs-key")) {
    const wrong = seasons?.kind === "needs-key" && seasons.wrongKey;
    return <SignInPage page="rewind" wrongKey={wrong} onKey={useKey} />;
  }
  const shown = shownDraft(chosen, user);
  return (
    <div class="ots-frame">
      <PageHeader
        page="rewind"
        back
        heading="Your best possible draft"
        help="hindsight"
        line="The team you could have had from your picks, if you had known."
      />
      {seasons === null && <Loading shape="card">Checking which seasons are ready…</Loading>}
      {none && (
        <Empty
          heading="No past season is ready yet"
          action={{ label: "Practice a draft", href: "/app/practice/" }}
        >
          Your best possible draft shows here once a season's results are in.
        </Empty>
      )}
      {ready && shown === null && (
        <Choose
          user={user}
          lists={lists}
          onUser={choose}
          onKey={useKey}
          onRetry={() => setAttempt((n) => n + 1)}
          onPick={setChosen}
        />
      )}
      {!none && shown !== null && (
        <Panel
          {...props}
          token={token}
          user={user}
          draft={shown}
          onKey={useKey}
          onBack={() => setChosen(null)}
        />
      )}
      <SiteFooter />
    </div>
  );
}
