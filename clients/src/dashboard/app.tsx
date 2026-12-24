/**
 * The dashboard: the same panel as the overlay, as a web page, for a phone or any
 * browser without the extension. The person signs in with Google (the server keeps
 * the session in a cookie this page's scripts can't read) or, on a server without
 * that, gives an access key; then a draft (its link or number). It then holds the
 * live channel itself.
 *
 * It is meant to be served by the backend, so the server is the page's own origin
 * and nothing is asked across origins. What it remembers (the token, the last
 * draft, the team per draft) is kept in this browser's local storage, on this
 * device only.
 */
import { useSiteTheme } from "../ui/useSiteTheme";
import { type PlayerTag } from "../core/tags";
import { useTags } from "./useTags";
import type { JSX } from "preact";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";

import type { DraftContext, Presence } from "../core/api.gen";
import { ChannelClient, ESPN_FEED_ID, type ChannelOptions } from "../core/channel";
import type { Hello } from "../core/messages";
import { sayPresence, type FetchLike } from "../core/presence";
import { checkServerUrl } from "../core/server-url";
import { draftInAddress, followInAddress, leaveInAddress } from "./draft-address";
import { checkSeat } from "../core/seat-follow";
import { draftIdFromInput } from "../core/sleeper";
import { DraftStore } from "../core/state";
import type { ByHandOffer, Refind } from "../core/view";
import { LivePanel } from "../ui/LivePanel";
import { SiteFooter } from "../ui/SiteNav";
import { GoogleOrKey } from "../site/KeyForm";
import { PageHeader } from "../site/PageHeader";
import { PageTitle } from "../site/PageTitle";
import { GetReadyLineLater } from "../site/GetReadyLine";
import { EspnDrafts, type EspnDraft, type ReadFeeds } from "./espn-drafts";
import { wasRead } from "../league/draft-state";
import { leagueIdFromInput } from "../league/load";
import { SIGN_IN_FIRST_TO_FOLLOW, type Problem } from "../league/pasted";
import { noLeagueYet, useLeagueAnswer, useLeagueKind, type LeagueKind } from "./league-kind";
import { DraftBox, FollowLeague, submitDraft, type ReadLeague } from "./league-draft";
import { browserReadFeeds, useRefind, type DraftShape } from "./espn-refind";
import {
  followed,
  loadRemembered,
  saveRemembered,
  type Remembered,
  type TextStore,
} from "./remembered";
import { clearSavedLeague } from "../site/saved-league";
import { keepScreenOn } from "./wakelock";

export { loadRemembered, saveRemembered, type Remembered, type TextStore };

export const PLAYERS_PER_REPORT = 150;
export const OPTIONS_PER_ADVICE = 40;

export interface ClientLike {
  start(): void;
  retry(): void;
  stop(): void;
  online(): void;
  offline(): void;
}

/** Who is signed in, as the server says (`GET /auth/me`). */
export interface Account {
  /** Whether the server offers Sign in with Google. */
  readonly google: boolean;
  readonly signedIn: boolean;
  readonly email: string | null;
}

export interface AppProps {
  /** The server: the page's own origin when the backend serves it. */
  readonly serverUrl: string;
  readonly storage: TextStore;
  /** A draft named in the page's address (`?draft=`), if any. */
  readonly draftFromAddress?: string | null;
  /** A Sleeper league's number put back in the draft box after signing in (`?paste=`). */
  readonly pasteFromAddress?: string | null;
  readonly createClient?: (options: ChannelOptions) => ClientLike;
  /** For the person's word on who makes a team's picks; the browser's by default. */
  readonly fetch?: FetchLike;
  /** Asks the server who is signed in. Without it, the page asks for a key. */
  readonly loadAccount?: () => Promise<Account>;
  /** Ends the signed-in session at the server. */
  readonly signOut?: () => Promise<void>;
  /** Asks the server for the account's ESPN drafts; the browser's fetch by default. */
  readonly readFeeds?: ReadFeeds;
  /** Reads a Sleeper league's state, so a league's link or number can be followed. */
  readonly readLeague?: ReadLeague;
  /** The league chosen on the League page, if any: its draft is offered by name. */
  readonly leagueId?: string | null;
  /** The Sleeper username saved with that league: with it, a followed draft of that
   * league opens on the person's own team. Sent only to our own server. */
  readonly leagueUser?: string | null;
  /** Reads the person's prep-board tags (badges in the panel); without it, none. */
  readonly loadTags?: (token: string) => Promise<readonly PlayerTag[] | null>;
}

/** The league number carried back from sign-in, if it is one (nothing else is kept). */
function pastedNumber(text: string | null | undefined): string | null {
  return text === null || text === undefined ? null : leagueIdFromInput(text);
}

/** The server's sign-in page, coming back to this page (and draft) after. */
export function signInHref(draftId: string | null, leagueId: string | null = null): string {
  // A draft is followed on the way back; a league that was pasted is only put in the box.
  const back =
    draftId !== null
      ? `/app/?${new URLSearchParams({ draft: draftId })}`
      : leagueId !== null
        ? `/app/?${new URLSearchParams({ paste: leagueId })}`
        : "/app/";
  return `/auth/google/start?${new URLSearchParams({ next: back })}`;
}

/** Send the person's word on the team in `slot` and put the answer in `store`,
 * unless the page has moved on to another draft or team (`current()` is false). */
function sendPresence(
  props: AppProps,
  store: DraftStore,
  where: { readonly draftId: string; readonly token: string; readonly current: () => boolean },
  slot: number,
  presence: Presence,
): void {
  // One word at a time, so the answers cannot come back out of order.
  if (store.state.saying !== null) return;
  const checked = checkServerUrl(props.serverUrl);
  if (!checked.ok) {
    store.dispatch({ kind: "sayFailed", detail: checked.problem });
    return;
  }
  store.dispatch({ kind: "saying", slot });
  const deps = {
    // Same origin only: a signed-in page's cookie goes with it, nowhere else.
    fetch: props.fetch ?? ((url, init) => fetch(url, { ...init, credentials: "same-origin" })),
    baseUrl: checked.url,
    token: where.token,
    setTimeout: (callback: () => void, ms: number): unknown => setTimeout(callback, ms),
    clearTimeout: (handle: unknown) => clearTimeout(handle as ReturnType<typeof setTimeout>),
  } satisfies Parameters<typeof sayPresence>[0];
  void sayPresence(deps, where.draftId, slot, presence).then((result) => {
    if (!where.current()) return;
    store.dispatch(
      result.ok
        ? { kind: "said", teams: result.teams }
        : { kind: "sayFailed", detail: result.detail },
    );
  });
}

function TokenField(props: {
  readonly token: string;
  readonly onInput: (token: string) => void;
}): JSX.Element {
  return (
    <label>
      Access key
      <input
        name="token"
        type="password"
        value={props.token}
        onInput={(event) => props.onInput(event.currentTarget.value)}
        autocomplete="off"
        spellcheck={false}
      />
      <small>An access key you were given. It stays on this device.</small>
    </label>
  );
}

/** Who this page follows drafts as: signed in, a way to sign in, or a key field. */
function Who(props: {
  readonly account: Account | null;
  readonly draftId: string | null;
  readonly leagueId: string | null;
  readonly token: string;
  readonly onToken: (token: string) => void;
  readonly onSignOut: () => void;
}): JSX.Element {
  const { account } = props;
  if (account?.signedIn === true) {
    return (
      <p class="otd-who">
        Signed in as <strong>{account.email}</strong>.{" "}
        <button type="button" class="otd-link" onClick={props.onSignOut}>
          Sign out
        </button>
      </p>
    );
  }
  if (account?.google === true) {
    return (
      <GoogleOrKey href={signInHref(props.draftId, props.leagueId)}>
        <TokenField token={props.token} onInput={props.onToken} />
      </GoogleOrKey>
    );
  }
  return <TokenField token={props.token} onInput={props.onToken} />;
}

/** Where to go from here, under the form: the rest of the site is in the menu and footer. */
function PageLinks(): JSX.Element {
  return (
    <p class="otd-privacy">
      <a href="/app/league/">Your league this week</a>
      <a href="/app/board/">Get ready for a draft</a>
    </p>
  );
}

/** What went wrong with the box, and a page to go to for it when there is one. */
function ProblemLine(props: { readonly problem: Problem }): JSX.Element {
  const { message, link } = props.problem;
  return (
    <div class="otd-problem" role="alert">
      {message}
      {link === undefined ? null : (
        <>
          {" "}
          <a href={link.href}>{link.label}</a>
        </>
      )}
    </div>
  );
}

/** A part of the form shown at `at` ("top", before the link box, or "foot", after the button):
 * where it is shown depends on `away` (false: top; true: foot). `foot` wraps it in the quiet
 * style of the form's foot. */
function Place(props: {
  readonly at: "top" | "foot";
  readonly away: boolean;
  readonly quiet?: boolean;
  readonly children: JSX.Element;
}): JSX.Element | null {
  if ((props.at === "foot") !== props.away) return null;
  return props.quiet === true ? <div class="otd-who-foot">{props.children}</div> : props.children;
}

/** The account's ESPN drafts, asked for with the signed-in session or the typed key. */
function EspnDraftsFor(props: {
  readonly setup: {
    readonly serverUrl: string;
    readonly readFeeds: ReadFeeds | undefined;
    readonly onFollowEspn: (found: EspnDraft, token: string) => void;
  };
  readonly token: string;
  readonly signedIn: boolean;
  readonly league: LeagueKind;
}): JSX.Element {
  const { setup, signedIn } = props;
  const typed = props.token.trim();
  return (
    <EspnDrafts
      serverUrl={setup.serverUrl}
      token={signedIn ? "" : typed}
      ready={signedIn || (typed !== "" && typed.length <= 512)}
      read={setup.readFeeds}
      onFollow={(found) => setup.onFollowEspn(found, signedIn ? "" : typed)}
      league={props.league}
    />
  );
}

/** The "Follow the draft" press: a key too long to be right stops it, else the box is read. */
function follow(
  typed: { readonly draft: string; readonly token: string; readonly sent: string },
  props: {
    readonly readLeague: ReadLeague | undefined;
    readonly onGo: (draftId: string, token: string) => void;
  },
  to: {
    readonly setProblem: (problem: Problem | null) => void;
    readonly setReading: (reading: boolean) => void;
  },
): void {
  if (typed.token.trim().length > 512) {
    to.setProblem({ message: "That key is too long to be right." });
    return;
  }
  // Signed in: the session cookie goes with every request, no key needed.
  submitDraft(typed.draft, typed.sent, props.readLeague, {
    onGo: (draftId) => props.onGo(draftId, typed.sent),
    onProblem: to.setProblem,
    onReading: to.setReading,
  });
}

function Setup(props: {
  readonly serverUrl: string;
  readonly readFeeds: ReadFeeds | undefined;
  readonly onFollowEspn: (found: EspnDraft, token: string) => void;
  readonly remembered: Remembered;
  readonly account: Account | null;
  readonly onGo: (draftId: string, token: string) => void;
  readonly onSignOut: () => void;
  readonly storage: TextStore;
  readonly readLeague: ReadLeague | undefined;
  readonly leagueId: string | null;
  /** A league's number the person pasted before signing in. */
  readonly pasted?: string | null;
}): JSX.Element {
  const last = props.remembered.draftId;
  const [draft, setDraft] = useState(
    props.pasted ?? (last === null || ESPN_FEED_ID.test(last) ? "" : last),
  );
  const [token, setToken] = useState(props.remembered.token);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [reading, setReading] = useState(false);
  const signedIn = props.account?.signedIn === true;
  const sent = signedIn ? "" : token.trim();
  const league = useLeagueKind(props.storage);
  // A Sleeper league's own draft comes first: the ESPN note goes under the link box.
  const espn = <EspnDraftsFor setup={props} token={token} signedIn={signedIn} league={league} />;
  // Whether this device already has a way in, when the page opened: then the sign-in sits at
  // the foot. A key the server turned away brings it back up, next to its message.
  const known = signedIn || props.remembered.token.trim() !== "";
  const placed = known && problem?.message !== SIGN_IN_FIRST_TO_FOLLOW.message;
  const who = (
    <Who
      account={props.account}
      draftId={draftIdFromInput(draft)}
      leagueId={leagueIdFromInput(draft)}
      token={token}
      onToken={setToken}
      onSignOut={props.onSignOut}
    />
  );
  return (
    <div class="ots-frame">
      <PageHeader page="panel" title="draft" />
      <form
        class="otd-setup"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          if (!reading) follow({ draft, token, sent }, props, { setProblem, setReading });
        }}
      >
        <SetupIntro signedIn={signedIn} storage={props.storage} />
        <GetReadyLineLater storage={props.storage} />
        <Place at="top" away={league?.platform === "sleeper"}>
          {espn}
        </Place>
        <FollowLeague
          leagueId={props.leagueId}
          token={sent}
          ready={signedIn || (sent !== "" && sent.length <= 512)}
          read={props.readLeague}
          onFollow={(draftId) => props.onGo(draftId, sent)}
        />
        <Place at="top" away={placed}>
          {who}
        </Place>
        <DraftBox value={draft} onInput={setDraft} />
        {problem === null ? null : <ProblemLine problem={problem} />}
        <button type="submit" disabled={reading}>
          Follow the draft
        </button>
        <Place at="foot" away={league?.platform === "sleeper"}>
          {espn}
        </Place>
        <Place at="foot" away={placed} quiet>
          {who}
        </Place>
        <PageLinks />
      </form>
      <SiteFooter />
    </div>
  );
}

/** What the dashboard asks of the server: with a team, its report and advice too; the
 * draft report once the draft is over either way. */
function helloFor(token: string, slot: number | null): Hello {
  return slot === null
    ? { token, report: true }
    : {
        token,
        slot,
        top: PLAYERS_PER_REPORT,
        advice: true,
        adviceTop: OPTIONS_PER_ADVICE,
        report: true,
      };
}

/** A channel client for `options`, not started; or null, with the reason given to
 * `store` as a stopped status, when this page may not or cannot make one. */
function openChannel(
  store: DraftStore,
  options: ChannelOptions,
  createClient: AppProps["createClient"],
): ClientLike | null {
  const stopped = (detail: string): null => {
    store.dispatch({
      kind: "status",
      status: { phase: "stopped", reason: "unconfigured", detail },
    });
    return null;
  };
  // As in the extension: the token goes in the hello, so it is only ever sent over
  // https (or to this computer). A page opened over plain http on a network says
  // so and connects nowhere.
  if (!checkServerUrl(options.baseUrl).ok) {
    return stopped("This page must be opened over https:// to keep your key private.");
  }
  try {
    return (createClient ?? ((o: ChannelOptions) => new ChannelClient(o)))(options);
  } catch (error) {
    return stopped(error instanceof Error ? error.message : "");
  }
}

/** Start `client`, and have it try at once (not after its back-off, up to 30 s) when
 * the phone says its network is back, or when the page is looked at again: a phone
 * that slept in a pocket drops the connection, and a browser slows a hidden page's
 * timers, so the board could still be the old one when the person looks to pick.
 * The screen is kept on meanwhile (a locked phone drops the connection too), until
 * `store` hears that the draft is over. Returns what stops all of it. */
function run(client: ClientLike, store: DraftStore): () => void {
  client.start();
  const online = (): void => client.online();
  const offline = (): void => client.offline();
  const shown = (): void => {
    if (document.visibilityState === "visible") client.online();
  };
  window.addEventListener("online", online);
  window.addEventListener("offline", offline);
  document.addEventListener("visibilitychange", shown);
  let releaseScreen: (() => void) | null = keepScreenOn();
  const letScreenSleep = (): void => {
    releaseScreen?.();
    releaseScreen = null;
  };
  const unsubscribe = store.subscribe((state) => {
    if (state.live?.snapshot.status === "complete") letScreenSleep();
  });
  return () => {
    unsubscribe();
    letScreenSleep();
    window.removeEventListener("online", online);
    window.removeEventListener("offline", offline);
    document.removeEventListener("visibilitychange", shown);
    client.stop();
  };
}

/** Who is signed in: null until the server says (or for good, if it can't). */
function useAccount(
  loadAccount: AppProps["loadAccount"],
): [Account | null, (change: (was: Account | null) => Account | null) => void] {
  const [account, setAccount] = useState<Account | null>(null);
  useEffect(() => {
    if (loadAccount === undefined) return undefined;
    let live = true;
    loadAccount().then(
      (found) => {
        if (live) setAccount(found);
      },
      () => undefined, // the server can't say: the key field stays
    );
    return () => {
      live = false;
    };
  }, [loadAccount]);
  return [account, setAccount];
}

/** End the session at the server, then show the page signed out (whatever it said). */
async function signOutThen(
  signOut: AppProps["signOut"],
  store: TextStore,
  setAccount: (change: (was: Account | null) => Account | null) => void,
): Promise<void> {
  try {
    await signOut?.();
  } catch {
    // The server can't be reached: this page still forgets who was signed in.
  } finally {
    clearSavedLeague(store); // clear saved setup on sign out
    setAccount((was) => (was === null ? null : { ...was, signedIn: false, email: null }));
  }
}

/** What is remembered once the draft is followed under the id `to`, as the team in
 * column `slot` there (null: not known, so the panel asks). */
function movedTo(was: Remembered, to: string, slot: number | null): Remembered {
  const { [to]: _old, ...others } = was.slots;
  return withoutLooked(
    withoutManager(
      { ...was, draftId: to, slots: slot === null ? others : { ...others, [to]: slot } },
      to,
    ),
    to,
  );
}

/** `draftId`'s team is no manager in particular until a live board says who holds it. */
function withoutManager(was: Remembered, draftId: string): Remembered {
  const { managers, ...rest } = was;
  if (managers === undefined || !Object.hasOwn(managers, draftId)) return was;
  const { [draftId]: _old, ...left } = managers;
  return Object.keys(left).length === 0 ? rest : { ...rest, managers: left };
}

/** The board says who holds the team's column. */
function withManager(was: Remembered, draftId: string, managerId: string): Remembered {
  return { ...was, managers: { ...was.managers, [draftId]: managerId } };
}

/** The team's manager moved to `slot` in the draft order: the team stays, its column moves. */
function withMovedSeat(was: Remembered, draftId: string, slot: number): Remembered {
  const { [draftId]: _old, ...others } = was.slots;
  return { ...was, slots: { ...others, [draftId]: slot } };
}

/** The team's manager left the draft: no team is held for it (the panel asks). */
function withoutSeat(was: Remembered, draftId: string): Remembered {
  const { [draftId]: _old, ...others } = was.slots;
  return withoutLooked(withoutManager({ ...was, slots: others }, draftId), draftId);
}

/** What is remembered once `slot` is chosen for `draftId`: the newest choice goes
 * last, so the oldest drafts are the ones forgotten. */
function withSlot(was: Remembered, draftId: string, slot: number): Remembered {
  const { [draftId]: _old, ...others } = was.slots;
  return withoutLooked(
    withoutManager({ ...was, slots: { ...others, [draftId]: slot } }, draftId),
    draftId,
  );
}

/** `slot` was found by the page (not chosen by hand): it is looked up again next time. */
function withLookedSlot(was: Remembered, draftId: string, slot: number): Remembered {
  const { [draftId]: _old, ...others } = was.slots;
  const looked = [...(was.looked ?? []).filter((id) => id !== draftId), draftId];
  return withoutManager({ ...was, slots: { ...others, [draftId]: slot }, looked }, draftId);
}

/** `draftId`'s team is a hand-made choice from now on. */
function withoutLooked(was: Remembered, draftId: string): Remembered {
  const { looked, ...rest } = was;
  const left = (looked ?? []).filter((id) => id !== draftId);
  return left.length === 0 ? rest : { ...rest, looked: left };
}

/** What is remembered once a listed ESPN draft is tapped: the team chosen for it
 * before, else the person's own. */
function followingEspn(was: Remembered, found: EspnDraft, token: string): Remembered {
  const team = was.slots[found.feedId] ?? found.slot;
  const slots = team === null ? was.slots : { ...was.slots, [found.feedId]: team };
  return { ...was, draftId: found.feedId, token, slots };
}

/** Hold the live channel of the draft being followed (none while `draftId` is null),
 * passing what it says to `store`. */
function useChannel(
  props: AppProps,
  store: DraftStore,
  opened: { current: number },
  setClient: (client: ClientLike | null) => void,
  following: {
    readonly draftId: string | null;
    readonly slot: number | null;
    readonly token: string;
    /** The ESPN draft room was reloaded: this id took over the one followed. */
    readonly onMoved: (to: string, slot: number | null) => void;
    /** A live board arrived: the draft order may have changed under the team. */
    readonly onLive: (context: DraftContext) => void;
  },
): void {
  const { draftId, slot, token } = following;
  // The latest one, without opening the channel again when only it has changed.
  const moved = useRef(following.onMoved);
  moved.current = following.onMoved;
  const live = useRef(following.onLive);
  live.current = following.onLive;
  useEffect(() => {
    if (draftId === null) return undefined;
    opened.current += 1;
    store.dispatch({ kind: "reset" });
    const made = openChannel(
      store,
      {
        baseUrl: props.serverUrl,
        draftId,
        hello: helloFor(token, slot),
        onStatus: (status) => store.dispatch({ kind: "status", status, at: Date.now() }),
        onMessage: (message) => {
          if (message.type === "moved") moved.current(message.draftId, message.slot);
          else {
            store.dispatch({ kind: "message", message, heardAt: Date.now() });
            if (message.type === "live") live.current(message.snapshot.context);
          }
        },
      },
      props.createClient,
    );
    if (made === null) return undefined;
    setClient(made);
    const stop = run(made, store);
    return () => {
      stop();
      setClient(null);
    };
  }, [draftId, slot, token, props.serverUrl, props.createClient, store]);
}

/** The league name and team count of the board on the page, if there is one. */
function shapeOf(store: DraftStore): DraftShape | null {
  const context = store.state.live?.snapshot.context;
  if (context === undefined) return null;
  return { leagueName: context.leagueName ?? null, teams: context.settings.teams };
}

/** True while the channel has been told "not found" for good. */
function useNotFound(store: DraftStore): boolean {
  const lost = (): boolean => {
    const { connection } = store.state;
    return connection.phase === "stopped" && connection.reason === "notFound";
  };
  const [notFound, setNotFound] = useState(lost);
  useEffect(() => {
    setNotFound(lost());
    return store.subscribe(() => setNotFound(lost()));
  }, [store]);
  return notFound;
}

type EspnShape = { readonly feedId: string; readonly shape: DraftShape };

/** Look for the followed ESPN draft again when the server no longer knows its feed. */
function useEspnRefind(
  props: AppProps,
  store: DraftStore,
  now: {
    readonly following: boolean;
    readonly draftId: string | null;
    readonly slot: number | null;
    readonly remembered: Remembered;
    readonly update: (next: Remembered) => void;
  },
): { readonly refind: Refind | null; readonly noteDraft: (found: EspnDraft) => void } {
  const { following, draftId, slot, remembered, update } = now;
  const espnShape = useRef<EspnShape | null>(null);
  const notFound = useNotFound(store);
  const checkedUrl = checkServerUrl(props.serverUrl);
  const known = espnShape.current?.feedId === draftId ? espnShape.current?.shape : null;
  const refind = useRefind({
    active: following && notFound && draftId !== null && ESPN_FEED_ID.test(draftId),
    url: checkedUrl.ok ? `${checkedUrl.url}/api/v1/espn/feeds/mine` : null,
    token: remembered.token,
    read: props.readFeeds ?? browserReadFeeds,
    shape: known ?? shapeOf(store),
    followed: draftId,
    onFound: (found) => {
      espnShape.current = {
        feedId: found.feedId,
        shape: { leagueName: found.leagueName, teams: found.teams },
      };
      update(movedTo(remembered, found.feedId, slot ?? found.slot));
    },
  });
  const noteDraft = (found: EspnDraft): void => {
    espnShape.current = {
      feedId: found.feedId,
      shape: { leagueName: found.leagueName, teams: found.teams },
    };
  };
  return { refind, noteDraft };
}

/** Goes on by hand from the followed draft on the Practice page, in a new tab: this draft
 * keeps running behind it. */
export function openPractice(offer: ByHandOffer): void {
  const ask = new URLSearchParams({ from: offer.draftId, slot: String(offer.slot) });
  window.open(`practice/?${ask.toString()}`, "_blank", "noopener");
}

/** The title and its line; for someone signed in with no league, the way to choose one. */
function SetupIntro(props: {
  readonly signedIn: boolean;
  readonly storage: TextStore;
}): JSX.Element {
  const answer = useLeagueAnswer(props.storage);
  if (!props.signedIn || !noLeagueYet(answer)) {
    return (
      <PageTitle title="Draft night">
        Follow a draft from this device: who to take, and who will still be there.
      </PageTitle>
    );
  }
  return (
    <>
      <PageTitle title="Draft night">
        On draft night this page tells you who to take, and who will still be there next time.
      </PageTitle>
      <a class="otd-choose-league" href="/app/league/">
        Choose your league
      </a>
    </>
  );
}

/** The page before a draft is followed: where to name it, or pick one. */
function SetupScreen(screen: {
  readonly props: AppProps;
  readonly remembered: Remembered;
  readonly account: Account | null;
  readonly update: (next: Remembered) => void;
  readonly onFollow: (found: EspnDraft) => void;
  readonly setFollowing: (following: boolean) => void;
  readonly setAccount: (change: (was: Account | null) => Account | null) => void;
}): JSX.Element {
  const { props, remembered, update, setFollowing } = screen;
  return (
    <Setup
      serverUrl={props.serverUrl}
      storage={props.storage}
      readFeeds={props.readFeeds}
      onFollowEspn={(found, token) => {
        screen.onFollow(found);
        update(followingEspn(remembered, found, token));
        setFollowing(true);
      }}
      remembered={remembered}
      account={screen.account}
      onSignOut={() => void signOutThen(props.signOut, props.storage, screen.setAccount)}
      readLeague={props.readLeague}
      leagueId={props.leagueId ?? null}
      pasted={pastedNumber(props.pasteFromAddress)}
      onGo={(nextDraft, token) => {
        update({ ...remembered, draftId: nextDraft, token });
        setFollowing(true);
      }}
    />
  );
}

export function App(props: AppProps): JSX.Element {
  const store = useMemo(() => new DraftStore(), []);
  // A draft named in the address, if it is one: nonsense there is as good as nothing.
  const named = useMemo(
    () => (props.draftFromAddress ? followed(props.draftFromAddress.trim()) : null),
    [props.draftFromAddress],
  );
  const [remembered, setRemembered] = useState(() => {
    const loaded = loadRemembered(props.storage);
    return named === null ? loaded : { ...loaded, draftId: named };
  });
  // Following starts by itself only for a draft named in the address: a link someone
  // was sent should just work. Otherwise the person presses the button.
  const [following, setFollowing] = useState(named !== null);
  const [client, setClient] = useState<ClientLike | null>(null);
  const [account, setAccount] = useAccount(props.loadAccount);
  // Counts channels opened, so an answer about an earlier draft or team is dropped.
  const opened = useRef(0);
  const draftId = remembered.draftId;
  const slot = draftId === null ? null : (remembered.slots[draftId] ?? null);
  const tags = useTags(props.loadTags, following ? remembered.token : null);
  const siteTheme = useSiteTheme();

  const update = (next: Remembered): void => {
    setRemembered(next);
    saveRemembered(props.storage, next, remembered);
  };

  const now = { following, draftId, slot, remembered, update };
  const { refind, noteDraft } = useEspnRefind(props, store, now);
  const seat = useSeat(props, now);
  const order = useOrderChange(now);
  const leave = useDraftAddress({ ...now, setFollowing });

  useChannel(props, store, opened, setClient, {
    draftId: following ? draftId : null,
    slot,
    token: remembered.token,
    onMoved: (to, column) => update(movedTo(remembered, to, column)),
    onLive: order.onLive,
  });

  if (!following || draftId === null) {
    return (
      <SetupScreen
        props={props}
        remembered={remembered}
        account={account}
        update={update}
        onFollow={(found) => noteDraft(found)}
        setFollowing={setFollowing}
        setAccount={setAccount}
      />
    );
  }
  return (
    <LivePanel
      wholePage
      theme={siteTheme}
      store={store}
      refind={refind}
      slot={slot}
      findingTeam={seat.finding}
      notice={seat.notice ?? order.notice}
      tags={tags}
      keepersPage="keepers/"
      onGoByHand={openPractice}
      onChooseSlot={(chosen) => {
        if (chosen === slot) {
          // Confirmed by hand: never looked for again, and the channel stays as it is.
          if ((remembered.looked ?? []).includes(draftId))
            update(withoutLooked(remembered, draftId));
          return;
        }
        // What is held is another team's (or no team's): drop it now, not a frame later.
        order.clear();
        store.dispatch({ kind: "reset" });
        update(withSlot(remembered, draftId, chosen));
      }}
      onSayPresence={(team, presence) => {
        const ticket = opened.current;
        const current = (): boolean => opened.current === ticket;
        sendPresence(props, store, { draftId, token: remembered.token, current }, team, presence);
      }}
      onRetry={() => client?.retry()}
      onOpenSettings={leave}
      onChooseAnotherDraft={leave}
    />
  );
}

/** The team held belongs to a manager, not to a column: when a live board puts that
 * manager in another column (the commissioner reshuffled), the page follows them there
 * and says so once. A manager who left the draft clears the team, so the panel asks. */
function useOrderChange(now: SeatNow): {
  readonly onLive: (context: DraftContext) => void;
  readonly notice: string | null;
  readonly clear: () => void;
} {
  const [said, setSaid] = useState<{ draftId: string; text: string } | null>(null);
  const latest = useRef(now);
  latest.current = now;
  useEffect(() => {
    if (!now.following) setSaid(null);
  }, [now.following]);
  const onLive = (context: DraftContext): void => {
    const { following, draftId, slot, remembered, update } = latest.current;
    if (!following || draftId === null || slot === null) return;
    const check = checkSeat(context, remembered.managers?.[draftId] ?? null, slot);
    if (check.kind === "same") return;
    if (check.kind === "learn") {
      update(withManager(remembered, draftId, check.managerId));
      return;
    }
    setSaid({ draftId, text: check.notice });
    update(
      check.kind === "gone"
        ? withoutSeat(remembered, draftId)
        : withMovedSeat(remembered, draftId, check.slot),
    );
  };
  const notice = said !== null && said.draftId === now.draftId ? said.text : null;
  return { onLive, notice, clear: () => setSaid(null) };
}

/** The followed draft and the page's address go together (`draft-address.ts` has the rule):
 * following puts the draft in the address, so a reload or the Back button of a phone that
 * threw the page away finds it again; Back leaves the draft for the setup form, Forward
 * follows it again. Returns what leaves the draft for the form, taking it out of the
 * address too. */
function useDraftAddress(
  now: SeatNow & { readonly setFollowing: (following: boolean) => void },
): () => void {
  const latest = useRef(now);
  latest.current = now;
  const { following, draftId } = now;
  useEffect(() => {
    if (following && draftId !== null) followInAddress(window.location, window.history, draftId);
  }, [following, draftId]);
  useEffect(() => {
    const onPop = (): void => {
      const { remembered, update, setFollowing } = latest.current;
      const named = followed((draftInAddress(window.location.href) ?? "").trim());
      if (named === null) {
        setFollowing(false);
        return;
      }
      if (named !== remembered.draftId) update({ ...remembered, draftId: named });
      setFollowing(true);
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  return () => {
    // Back one step when following added one (the page hears that Back too and shows the
    // form again); else the address is cleaned where it is.
    leaveInAddress(window.location, window.history);
    now.setFollowing(false);
  };
}

/** How long the panel says "Finding your team…" before it asks, as it always has. */
export const SEAT_WAIT_MS = 2_000;

/** A followed Sleeper draft of the league chosen on the League page: ask the server for
 * the saved username's seat in its draft order and take it. The follow itself has
 * started already; this only fills the team in. With no team remembered, `finding` says
 * the panel is still looking (for at most :data:`SEAT_WAIT_MS`, or until the answer
 * comes). A team found this way is looked for again whenever the draft is opened, and
 * `notice` says so once if the order has changed since. A late answer is used only
 * while the same draft is followed and the team is as it was when asking; a team chosen
 * by hand always wins and is never looked for again. */
function useSeat(
  props: AppProps,
  now: SeatNow,
): { readonly finding: boolean; readonly notice: string | null } {
  const { following, draftId, slot, remembered } = now;
  const { leagueId, leagueUser, readLeague } = props;
  const token = remembered.token;
  const [done, setDone] = useState<string | null>(null);
  const [said, setSaid] = useState<{ draftId: string; seat: number; text: string } | null>(null);
  const latest = useRef(now);
  latest.current = now;
  const asking =
    following &&
    draftId !== null &&
    (slot === null || (remembered.looked ?? []).includes(draftId)) &&
    !ESPN_FEED_ID.test(draftId) &&
    typeof leagueId === "string" &&
    typeof leagueUser === "string" &&
    readLeague !== undefined;
  useEffect(() => {
    if (!asking || draftId === null || !leagueId || !leagueUser || readLeague === undefined) {
      return undefined;
    }
    let live = true;
    const asked = latest.current.slot;
    const timer = setTimeout(() => setDone(draftId), SEAT_WAIT_MS);
    const finish = (): void => {
      if (live) setDone(draftId);
    };
    void readLeague(leagueId, token, leagueUser).then((got) => {
      finish();
      if (!live || !wasRead(got) || got.draftSlot === null) return;
      const { state } = got;
      if (state.kind === "drafted" || state.kind === "over" || state.draftId !== draftId) return;
      const text = takeSeat(latest.current, draftId, asked, got.draftSlot);
      if (text !== null) setSaid({ draftId, seat: got.draftSlot, text });
    }, finish);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [asking, draftId, leagueId, leagueUser, readLeague, token]);
  // Said while that draft is followed with that seat, and once: leaving ends it.
  useEffect(() => {
    if (!following) setSaid(null);
  }, [following]);
  const notice = said !== null && said.draftId === draftId && said.seat === slot ? said.text : null;
  return { finding: asking && slot === null && done !== draftId, notice };
}

type SeatNow = {
  readonly following: boolean;
  readonly draftId: string | null;
  readonly slot: number | null;
  readonly remembered: Remembered;
  readonly update: (next: Remembered) => void;
};

/** Save the seat Sleeper named, if nothing changed while asking: still this draft, still
 * the team that was held when asking, and (when one was held) still not a hand-made
 * choice. Returns what to tell the person, or `null` for nothing. */
function takeSeat(
  cur: SeatNow,
  draftId: string,
  asked: number | null,
  seat: number,
): string | null {
  const byPage = (cur.remembered.looked ?? []).includes(draftId);
  if (!cur.following || cur.draftId !== draftId || cur.slot !== asked) return null;
  if (asked !== null && !byPage) return null;
  if (seat === asked) return null;
  cur.update(withLookedSlot(cur.remembered, draftId, seat));
  return asked === null ? null : `Your seat changed from ${asked} to ${seat} in Sleeper.`;
}
