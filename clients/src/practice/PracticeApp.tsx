/**
 * The practice page (`/app/practice/`): a whole draft against computer leaguemates.
 *
 * The person chooses a league (settings, or their Sleeper league and their team in
 * it); the server holds the draft and drafts for every other seat with the pick model,
 * each Sleeper leaguemate starting from their own past drafts. The person picks from
 * the list on the left; on the right is the same panel as in a live draft (who to take,
 * who will last, and the draft report at the end), on the draft's live channel.
 */
import { AgainButton } from "../site/AgainButton";
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";

import type { ChannelOptions } from "../core/channel";
import type { PlayerTag } from "../core/tags";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { PageHeader } from "../site/PageHeader";
import { leagueOfPractice, rememberPracticeDone, rememberPracticeStart } from "../site/ready";
import { sendPrepDone } from "../site/prep-done";
import { SiteFooter } from "../ui/SiteNav";
import {
  carryOverAsk,
  endPractice,
  practiceState,
  startFromDraft,
  startPractice,
  type Client,
  type PracticeFetch,
  type PracticeSettings,
  type PracticeState,
} from "./load";
import { boardNow } from "./as-shown";
import { bindClock } from "./clock";
import { FromTry } from "./FromTry";
import {
  copyOf,
  loadHandCopy,
  PRACTICE_ID,
  RestartOffer,
  saveHandCopy,
  type HandCopy,
  again,
  kept,
} from "./hand-copy";
import { PastDrafts } from "./Past";
import { PastYearRow } from "./next";
import { forgetPast, freshLast, lastAlone, loadLast, loadPast, saveLast } from "./past-list";
import { DraftLater } from "./PanelLater";
import { useHeadingAfter } from "./place";
import { useSender } from "./sender";
import { KeyForm, SignInRanOut } from "../site/KeyForm";
import { askAccountAgain } from "../site/account-probe";
import { cleanSetup, saveSetup, type LeagueSetup } from "../site/league-setup";
import { loadSetupWithLeague, sleeperUserOf } from "../site/league-link";
import { DraftsOnly } from "../site/DraftsOnly";
import { LeagueBar } from "../site/LeagueBar";
import { SetupForm, StartProblem, type SetupFormProps } from "./Setup";
import type { SpotOffer } from "./Spot";
import { SpotBoard } from "./SpotBoard";

export interface PracticeAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: PracticeFetch;
  /** A Sleeper league named in the page's address (`?league=`): the form opens on it and
   * reads its teams. Anything that is not a league's number is ignored. */
  readonly leagueFromAddress?: string | null;
  /** An ESPN league named in the address (`?espn=`): the form opens on "ESPN league" with
   * it chosen. Anything that is not digits is ignored. */
  readonly espnFromAddress?: string | null;
  /** Reads the person's prep-board tags (badges in the panel); without it, none. */
  readonly loadTags?: (token: string) => Promise<readonly PlayerTag[] | null>;
  /** Saves a tag, for the star beside a player ("My list"); without it, no stars. */
  readonly saveTag?: (token: string, tag: PlayerTag) => Promise<boolean>;
  /** The page's query string (`?from=…&slot=…` asks to go on by hand from a followed
   * draft); left out, none. */
  readonly search?: string;
  /** Takes the ask's words out of the address once it has been used. */
  readonly onCarried?: () => void;
  /** The live channel; a real one by default. Tests pass their own. */
  readonly createClient?: (options: ChannelOptions) => {
    start(): void;
    stop(): void;
    retry(): void;
  };
}

const KEY = "ontheclock.practice.v1";

/** The practice draft this browser was last in, if any. */
export function rememberedDraft(storage: TextStore): string | null {
  const saved = storage.getItem(KEY);
  return saved !== null && PRACTICE_ID.test(saved) ? saved : null;
}

function remember(storage: TextStore, draftId: string | null): void {
  storage.setItem(KEY, draftId ?? "");
}

/** What a draft was started with, for "Draft again" at its end (a reload keeps it). */
function keepLast(
  storage: TextStore,
  draft: PracticeState | null,
  settings: PracticeSettings | undefined,
): void {
  if (draft === null || draft.byHand) return;
  saveLast(storage, freshLast(draft.draftId, settings ?? null, lastAlone(storage)));
}

/** The settings a by-hand draft was started with, and which draft they belong to: the
 * browser's copy of another draft's settings is never saved with this board. */
interface SetupOf {
  readonly draftId: string | null;
  readonly settings: PracticeSettings;
}

/** Finds the draft this browser was last in. A by-hand draft the server no longer has (a
 * 404, and only that) is offered again from the picks the browser kept; any other failure
 * is a problem to retry, never a reason to start a second draft. Runs again for a new key:
 * a draft the server refused to show is still remembered. */
function useResume(
  storage: TextStore,
  api: Client,
  draft: PracticeState | null,
  setDraft: (draft: PracticeState) => void,
): {
  readonly resuming: boolean;
  readonly lost: HandCopy | null;
  readonly setLost: (copy: HandCopy | null) => void;
  readonly setup: SetupOf | null;
  readonly setSetup: (setup: SetupOf | null) => void;
  readonly trouble: string | null;
  readonly retry: () => void;
} {
  const [setup, setSetup] = useState<SetupOf | null>(() => {
    const last = loadLast(storage, rememberedDraft(storage));
    if (last?.settings) return { draftId: last.draftId, settings: last.settings };
    const kept = loadHandCopy(storage);
    return kept === null ? null : { draftId: kept.draftId, settings: kept.settings };
  });
  const [lost, setLost] = useState<HandCopy | null>(null);
  const [trouble, setTrouble] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [resuming, setResuming] = useState(() => rememberedDraft(storage) !== null);
  useEffect(() => {
    const saved = rememberedDraft(storage);
    if (saved === null || draft !== null) return;
    setTrouble(null);
    void practiceState(api, saved).then((answer) => {
      const kept = loadHandCopy(storage);
      const mine = kept !== null && kept.draftId === saved;
      if (answer.ok) setDraft(answer.value);
      else if (answer.status === 404 && mine) setLost(kept);
      else if (answer.status === 404) remember(storage, null);
      else if (answer.status !== 401 && answer.status !== 403) setTrouble(answer.message);
      setResuming(false);
    });
  }, [api.token, attempt]);
  return {
    resuming,
    lost,
    setLost,
    setup,
    setSetup,
    trouble,
    retry: () => setAttempt((n) => n + 1),
  };
}

/** The page's client for the server, with the access key it has and a way to take a new
 * one once the server turns a request away. */
function useKeyedClient(props: PracticeAppProps): {
  readonly api: Client;
  readonly token: string;
  readonly refused: boolean;
  readonly useKey: (key: string) => void;
} {
  const [token, setToken] = useState(() => loadRemembered(props.storage).token);
  // Set once the server turns a request away, so this page can take a key itself.
  const [refused, setRefused] = useState(false);
  const api: Client = useMemo(
    () => ({
      fetch: async (url, init) => {
        const answer = await props.fetch(url, init);
        if (answer.status === 401 || answer.status === 403) setRefused(true);
        // The sign-in may have run out since the page asked who is here.
        if (answer.status === 401 && token === "") void askAccountAgain();
        return answer;
      },
      baseUrl: props.serverUrl,
      token,
    }),
    [props.fetch, props.serverUrl, token],
  );
  const useKey = (key: string): void => {
    saveRemembered(props.storage, { ...loadRemembered(props.storage), token: key });
    setToken(key);
    setRefused(false);
  };
  return { api, token, refused, useKey };
}

/** Starting a by-hand draft again from the picks the browser kept, and dropping them on
 * purpose (the board and the offer ask first). */
function useRestart(
  api: Client,
  storage: TextStore,
  show: (draft: PracticeState | null, settings?: PracticeSettings) => void,
): {
  readonly restartProblem: string | null;
  readonly startAgain: (copy: HandCopy) => void;
  /** Drops the browser's copy: the offer's own button always, a board's "drop" only when
   * the copy is that board's own (another draft's copy is not on screen to be dropped). */
  readonly dropHand: (board?: string) => void;
} {
  const [restartProblem, setRestartProblem] = useState<string | null>(null);
  const [, setDropped] = useState(0);
  const dropHand = (board?: string): void => {
    const kept = loadHandCopy(storage);
    if (board === undefined || kept === null || kept.draftId === board) saveHandCopy(storage, null);
    show(null);
    setDropped((n) => n + 1); // the offer is read from storage: draw it again
  };
  const startAgain = (copy: HandCopy): void => {
    setRestartProblem(null);
    void startPractice(api, again(copy)).then((answer) => {
      if (!answer.ok) {
        setRestartProblem(answer.message);
        return;
      }
      show(answer.value, copy.settings);
      // The old draft may still be on the server (a practice draft was started between):
      // end it, or two unfinished by-hand drafts would block practice drafts.
      if (copy.draftId !== answer.value.draftId) void endPractice(api, copy.draftId);
    });
  };
  return { restartProblem, startAgain, dropHand };
}

/** A link from the live panel (`?from=<draft>&slot=<n>`) goes on by hand from the board the
 * server has: one request, no pick typed again. Runs once the earlier draft has been looked
 * for, and again for a new key; the ask stays in the address until it worked. */
function useCarryOver(
  api: Client,
  props: PracticeAppProps,
  waiting: boolean,
  onStarted: (draft: PracticeState) => void,
): {
  readonly carrying: boolean;
  readonly problem: string | null;
  readonly retry: () => void;
} {
  const ask = useMemo(() => carryOverAsk(props.search ?? ""), [props.search]);
  const [problem, setProblem] = useState<string | null>(null);
  const [carrying, setCarrying] = useState(ask !== null);
  const [attempt, setAttempt] = useState(0);
  // The ask is used once: after it worked, a new key or a reload of the lookup never
  // sends it again (that would show the old board without the picks entered since).
  const used = useRef(false);
  useEffect(() => {
    if (ask === null || waiting || used.current) return;
    setProblem(null);
    setCarrying(true);
    void startFromDraft(api, ask.from, ask.slot).then((answer) => {
      setCarrying(false);
      if (answer.ok) {
        used.current = true;
        onStarted(answer.value);
        props.onCarried?.();
      } else if (answer.status !== 401 && answer.status !== 403) setProblem(answer.message);
    });
  }, [api.token, attempt, waiting]);
  return { carrying, problem, retry: () => setAttempt((n) => n + 1) };
}

// The server turned away a by-hand draft's pick or lookup as gone: offer it again from the
// picks the browser kept.
function useGone(
  storage: TextStore,
  draft: PracticeState | null,
  setLost: (kept: HandCopy | null) => void,
  setDraft: (draft: PracticeState | null) => void,
): [(status: number) => void, string | null] {
  const [endedId, setEnded] = useState<string | null>(null);
  const gone = (status: number): void => {
    const kept = loadHandCopy(storage);
    if (status !== 404 || draft === null) return;
    // A practice draft the server no longer has: say so (it can't be started again).
    if (!draft.byHand) {
      setEnded(draft.draftId);
      return;
    }
    if (kept === null || kept.draftId !== draft.draftId) return;
    setLost(kept);
    setDraft(null);
  };
  return [gone, endedId];
}

/** A finished practice draft counts for the league it was started for (Get ready list). */
function useReadyList(
  { storage, fetch, serverUrl }: PracticeAppProps,
  token: string,
  draft: PracticeState | null,
): void {
  const finished = draft?.complete === true ? draft.draftId : null;
  useEffect(() => {
    if (finished === null) return;
    const practicedAt = Date.now();
    const league = rememberPracticeDone(storage, finished, practicedAt);
    if (league !== undefined) sendPrepDone(fetch, serverUrl, token, league, { practicedAt });
  }, [finished]);
}

/** The browser's copy follows every change of a by-hand board. */
function useHandCopy(
  storage: TextStore,
  draft: PracticeState | null,
  setup: ReturnType<typeof useResume>["setup"],
): void {
  useEffect(() => {
    if (draft === null || !draft.byHand || setup === null) return;
    if (setup.draftId !== null && setup.draftId !== draft.draftId) return;
    saveHandCopy(storage, copyOf(draft, setup.settings));
  }, [draft, setup]);
}

/** Started for a league: finishing it counts for that league (the Get ready list). */
function countFor(
  storage: PracticeAppProps["storage"],
  draft: PracticeState | null,
  settings: PracticeSettings | undefined,
): void {
  const league = settings === undefined ? null : leagueOfPractice(settings);
  if (draft !== null && league !== null) rememberPracticeStart(storage, draft.draftId, league);
}

/** A snake draft started here has the pick clock as it was chosen; one entered by hand, an
 * auction and one from a shared pack have none. */
function startClock(
  storage: TextStore,
  draft: PracticeState | null,
  settings: PracticeSettings | undefined,
): void {
  if (draft === null || settings === undefined || draft.byHand || draft.auction !== null) return;
  bindClock(storage, boardNow(draft, null));
}

export function PracticeApp(props: PracticeAppProps): JSX.Element {
  const { api, token, refused, useKey } = useKeyedClient(props);
  const [draft, setDraft] = useState<PracticeState | null>(null);
  const { resuming, lost, setLost, setup, setSetup, trouble, retry } = useResume(
    props.storage,
    api,
    draft,
    setDraft,
  );
  useHeadingAfter(draft !== null);
  const [gone, endedId] = useGone(props.storage, draft, setLost, setDraft);
  const sender = useSender(api, setDraft, gone);
  useReadyList(props, token, draft);
  useHandCopy(props.storage, draft, setup);
  const show = (next: PracticeState | null, settings?: PracticeSettings) => {
    remember(props.storage, next?.draftId ?? null);
    keepLast(props.storage, next, settings);
    if (settings !== undefined) setSetup({ draftId: next?.draftId ?? null, settings });
    countFor(props.storage, next, settings);
    startClock(props.storage, next, settings);
    setLost(null);
    setDraft(next);
  };
  const { restartProblem, startAgain, dropHand } = useRestart(api, props.storage, show);
  const carry = useCarryOver(api, props, resuming, (next) => {
    setSetup(null);
    show(next);
  });
  if (resuming || carry.carrying) {
    return (
      <p class="otp-wait">
        {resuming ? "Finding your practice draft…" : "Carrying over the board…"}
      </p>
    );
  }
  const keyForm = refused && <KeyForm wrongKey={token !== ""} onKey={useKey} />;
  if (draft === null) {
    return (
      <BeforeDraft
        props={props}
        api={api}
        keyForm={keyForm}
        show={show}
        lost={lost}
        carry={carry}
        resume={{ trouble, retry }}
        restart={{ restartProblem, startAgain, dropHand }}
      />
    );
  }
  if (endedId !== null && endedId === draft.draftId) {
    return (
      <EndedDraft
        api={api}
        app={props}
        setup={setup}
        endedId={endedId}
        keyForm={keyForm}
        show={show}
      />
    );
  }
  return (
    <DraftLater
      props={props}
      token={token}
      draft={draft}
      api={api}
      sender={sender}
      onChange={setDraft}
      onStarted={show}
      onNew={() => show(null)}
      onDrop={() => dropHand(draft?.draftId)}
      onGone={gone}
      keyForm={keyForm}
    />
  );
}

/** The setup screen, with what stands in the way of it: a board to carry over or start again. */
function BeforeDraft(a: {
  readonly props: PracticeAppProps;
  readonly api: Client;
  readonly keyForm: ComponentChildren;
  readonly show: (next: PracticeState | null, settings?: PracticeSettings) => void;
  readonly lost: HandCopy | null;
  readonly carry: ReturnType<typeof useCarryOver>;
  readonly resume: { readonly trouble: string | null; readonly retry: () => void };
  readonly restart: ReturnType<typeof useRestart>;
}): JSX.Element {
  const { props, api, keyForm, show, lost, carry } = a;
  const { trouble, retry } = a.resume;
  const { restartProblem, startAgain, dropHand } = a.restart;
  const copy = lost ?? leftOver(props.storage);
  return (
    <SetupScreen
      api={api}
      league={props.leagueFromAddress ?? null}
      espn={props.espnFromAddress ?? null}
      props={props}
      token={api.token}
      keyForm={keyForm}
      onStarted={show}
      held={{ keptPicks: copy === null ? 0 : kept(copy), keptSales: copy?.sales !== undefined }}
    >
      <FromTry
        api={api}
        search={props.search ?? ""}
        onStarted={(draft) => {
          show(draft);
          props.onCarried?.();
        }}
      />
      {carry.problem === null ? null : (
        <ResumeTrouble message={carry.problem} onRetry={carry.retry} />
      )}
      {trouble === null ? null : <ResumeTrouble message={trouble} onRetry={retry} />}
      {copy === null || trouble !== null ? null : (
        <RestartOffer
          copy={copy}
          problem={restartProblem}
          onRestart={startAgain}
          onDrop={() => dropHand()}
        />
      )}
    </SetupScreen>
  );
}

/** The page's draft is gone from the server (a restart, three idle hours, or the same
 * account starting others elsewhere): one card, and a way to go on. */
function EndedDraft(props: {
  readonly api: Client;
  readonly app: PracticeAppProps;
  readonly setup: SetupOf | null;
  readonly endedId: string;
  readonly keyForm: ComponentChildren;
  readonly show: (draft: PracticeState | null, settings?: PracticeSettings) => void;
}): JSX.Element {
  const { api, show } = props;
  // Only the settings this very draft was started with: a carried board or another draft's
  // settings are never used to start again.
  const settings =
    props.setup?.draftId === null || props.setup?.draftId === props.endedId
      ? (props.setup?.settings ?? null)
      : null;
  const onStarted = show;
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [handOpen, setHandOpen] = useState(false);
  const again = async (): Promise<void> => {
    if (settings === null) return;
    setBusy(true);
    setProblem(null);
    const answer = await startPractice(api, settings);
    setBusy(false);
    if (answer.ok) onStarted(answer.value, settings);
    else {
      setProblem(answer.message);
      setHandOpen(answer.status === 409);
    }
  };
  return (
    <SetupScreen
      api={api}
      league={null}
      espn={null}
      props={props.app}
      token={api.token}
      keyForm={props.keyForm}
      onStarted={onStarted}
      held={{ keptPicks: 0 }}
      hideForm
    >
      <section class="otp-restart otp-ended" role="status" aria-label="Practice draft ended">
        <h2>This practice draft has ended</h2>
        <p>
          A practice draft ends when we restart, after three hours without a pick, or when you start
          others somewhere else.
        </p>
        {settings === null ? (
          <button type="button" onClick={() => show(null)}>
            Start a new one
          </button>
        ) : (
          <button type="button" disabled={busy} onClick={() => void again()}>
            {busy ? "The other teams are drafting…" : "Start a new one"}
          </button>
        )}
        <StartProblem
          api={api}
          problem={problem}
          handOpen={handOpen}
          onEnded={() => void again()}
          onNo={() => setHandOpen(false)}
        />
        {problem !== null && settings !== null ? (
          <button type="button" class="otp-quiet" onClick={() => show(null)}>
            Change the settings
          </button>
        ) : null}
      </section>
    </SetupScreen>
  );
}

/** A by-hand draft this browser has picks of that isn't finished (and isn't open now). */
function leftOver(storage: TextStore): HandCopy | null {
  const copy = loadHandCopy(storage);
  return copy !== null && copy.complete !== true && kept(copy) > 0 ? copy : null;
}

function ResumeTrouble(props: {
  readonly message: string;
  readonly onRetry: () => void;
}): JSX.Element {
  return (
    <div class="otp-restart" role="alert">
      <p>{props.message}</p>
      <AgainButton what="practice draft" onClick={props.onRetry} />
    </div>
  );
}

/** A link named a league that "Your league" is not: nothing on this page knows its spot. */
function isAnother(
  named: { readonly league: string | null; readonly espn: string | null },
  { source }: LeagueSetup,
): boolean {
  const own = "id" in source ? source.id : null;
  const id = named.league ?? named.espn;
  return (
    id !== null && (own !== id || source.kind !== (named.league === null ? "espn" : "sleeper"))
  );
}

/** What stands beside the form on a laptop, the rounds (`children`) first, and under it on a
 * phone (#3236). */
function Beside(props: {
  readonly past: ReturnType<typeof loadPast>;
  readonly onClear: () => void;
  readonly children: ComponentChildren;
}): JSX.Element {
  return (
    <div class="otp-beside">
      <PastYearRow />
      <PastDrafts past={props.past} onClear={props.onClear} />
      {props.children}
    </div>
  );
}

/** The first screen: the league to practice in (and, after a lost by-hand draft, the offer
 * to start it again). */
function SetupScreen(props: {
  readonly api: Client;
  readonly league: string | null;
  readonly espn: string | null;
  readonly props: PracticeAppProps;
  readonly token: string;
  readonly keyForm: ComponentChildren;
  readonly onStarted: (draft: PracticeState, settings: PracticeSettings) => void;
  /** What the browser kept of an unfinished by-hand draft. */
  readonly held: Pick<SetupFormProps, "keptPicks" | "keptSales">;
  readonly hideForm?: boolean;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { storage } = props.props;
  const [setup, setSetup] = useState(() => loadSetupWithLeague(storage));
  const [past, setPast] = useState(() => loadPast(storage));
  const [spot, setSpot] = useState<SpotOffer | null>(null);
  // Typed settings count as the person's once they set something, as in the league box.
  const saveSpot = (slot: number): void => {
    const read = setup.source.kind === "typed" ? { settingsRead: true } : {};
    const next = cleanSetup({ ...setup, ...read, slot }, setup);
    saveSetup(storage, next);
    setSetup(next);
  };
  return (
    <div class="ots-frame">
      <PageHeader
        page="practice"
        {...(props.hideForm === true
          ? {}
          : {
              line: "Draft against teams that pick the way real people do.",
            })}
      />
      <div class="otp-setup-wrap">
        <SignInRanOut />
        {props.children}
        {props.hideForm === true ? null : (
          <>
            <LeagueBar
              setup={setup}
              onChange={setSetup}
              storage={props.props.storage}
              serverUrl={props.props.serverUrl}
              token={props.token}
              fetch={props.props.fetch}
              lastSeason
            />
            <SetupForm
              api={props.api}
              storage={storage}
              onSpotSaved={saveSpot}
              setup={setup}
              league={props.league}
              espn={props.espn}
              user={sleeperUserOf(props.props.storage)}
              onStarted={props.onStarted}
              {...props.held}
              past={past}
              onSpot={setSpot}
            />
            {/* Under Start, not over it: Start stays on a phone's first screen (#1969). */}
            <DraftsOnly setup={setup} storage={props.props.storage} />
            <Beside
              past={past}
              onClear={() => {
                forgetPast(storage);
                setPast([]);
              }}
            >
              {spot === null && isAnother(props, setup) ? null : (
                <SpotBoard setup={setup} offer={spot} />
              )}
            </Beside>
          </>
        )}
        {props.keyForm}
      </div>
      <SiteFooter />
    </div>
  );
}
