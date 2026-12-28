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
import { draftName, DraftsBody, USER_KEY, UserForm } from "../rewind/DraftPicker";
import { loadDrafts, validUsername, type LoadedDrafts, type RewindFetch } from "../rewind/load";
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

interface Chosen {
  readonly draftId: string;
  readonly name: string;
}

/** The draft the address names, if it is a draft id. */
export function askedDraft(search: string): Chosen | null {
  const id = new URLSearchParams(search).get("draft") ?? "";
  return /^\d{1,25}$/.test(id) ? { draftId: id, name: "Your draft" } : null;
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

function Best({ best }: { readonly best: HindsightOut }): JSX.Element {
  return (
    <>
      <section class="ots-card otbd-summary" aria-labelledby="otbd-summary-title">
        <h2 id="otbd-summary-title">{headline(best)}</h2>
        <p>
          {totalWords(best)}, {marginWords(best)}.
        </p>
        <p class="ots-meaning">{realWords(best)}</p>
        <p class="ots-meaning">{NOBODY} The others' picks stay as they were.</p>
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
    void loadHindsight(fetch, serverUrl, token, draft.draftId, user).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, user, draft.draftId, attempt]);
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

/** The person's drafts, read once a username and the seasons are known. */
function useDrafts(
  props: HindsightProps,
  token: string,
  user: string,
  ready: boolean,
  attempt: number,
): LoadedDrafts | null {
  const [drafts, setDrafts] = useState<LoadedDrafts | null>(null);
  useEffect(() => {
    if (user === "" || !ready) return undefined;
    let live = true;
    setDrafts(null);
    void loadDrafts(props.fetch, props.serverUrl, token, user).then((result) => {
      if (live) setDrafts(result);
    });
    return () => {
      live = false;
    };
  }, [props.fetch, props.serverUrl, token, user, ready, attempt]);
  return drafts;
}

/** Whose drafts, then which one. */
function Choose(props: {
  readonly user: string;
  readonly drafts: LoadedDrafts | null;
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
      {props.user !== "" && (
        <DraftsBody
          loaded={props.drafts}
          onKey={props.onKey}
          onRetry={props.onRetry}
          onPick={(draft) => props.onPick({ draftId: draft.draftId, name: draftName(draft) })}
        />
      )}
    </>
  );
}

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
  const drafts = useDrafts(props, token, user, ready && chosen === null, attempt);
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
  const shown = user === "" ? null : chosen;
  return (
    <div class="ots-frame">
      <PageHeader
        page="rewind"
        back
        heading="Your best possible draft"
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
          drafts={drafts}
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
