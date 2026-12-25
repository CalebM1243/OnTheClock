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
import { useSiteTheme } from "../ui/useSiteTheme";
import { SERVER_OFF } from "../core/host-answer";
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";

import { ChannelClient, type ChannelOptions, type ChannelStatus } from "../core/channel";
import { DraftStore } from "../core/state";
import type { PlayerTag } from "../core/tags";
import { useTags } from "../dashboard/useTags";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { LivePanel } from "../ui/LivePanel";
import { PageHeader } from "../site/PageHeader";
import { leagueOfPractice, rememberPracticeDone, rememberPracticeStart } from "../site/ready";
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
import { DraftPlayers } from "../player/draft-players";
import { FromTry } from "./FromTry";
import { HandBoard } from "./Hand";
import {
  copyOf,
  loadHandCopy,
  PRACTICE_ID,
  RestartOffer,
  saveHandCopy,
  type HandCopy,
} from "./hand-copy";
import { AdvisedButton } from "./Advised";
import { Board, useSender, type Sender } from "./Board";
import { KeyForm, SignInRanOut } from "../site/KeyForm";
import { askAccountAgain } from "../site/account-probe";
import { loadSetupWithLeague } from "../site/league-link";
import { LeagueBar } from "../site/LeagueBar";
import { HEADING_ID } from "./place";
import { SetupForm, StartProblem } from "./Setup";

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
const ADVICE = { top: 150, advice: true, adviceTop: 40, report: true } as const;

/** The practice draft this browser was last in, if any. */
export function rememberedDraft(storage: TextStore): string | null {
  const saved = storage.getItem(KEY);
  return saved !== null && PRACTICE_ID.test(saved) ? saved : null;
}

function remember(storage: TextStore, draftId: string | null): void {
  storage.setItem(KEY, draftId ?? "");
}

/** The panel on the draft's live channel, for the person's team. */
function Advice(props: {
  readonly props: PracticeAppProps;
  readonly token: string;
  readonly draft: PracticeState;
  readonly api: Client;
  readonly sender: Sender;
  /** The channel says the server has no such draft. */
  readonly onGone: (status: number) => void;
}): JSX.Element {
  const { draftId, slot } = props.draft;
  const store = useMemo(() => new DraftStore(), [draftId]);
  // A practice draft the server lost shows the ended card, not the live panel's hint about
  // a Sleeper link or an ESPN draft (which is no use here).
  const { onGone } = props;
  useEffect(
    () =>
      store.subscribe(() => {
        const { connection } = store.state;
        if (connection.phase === "stopped" && connection.reason === "notFound") onGone(404);
      }),
    [store, onGone],
  );
  const [client, setClient] = useState<{ retry(): void } | null>(null);
  const siteTheme = useSiteTheme();
  const finished = useRef(props.draft.complete);
  finished.current = props.draft.complete;
  const { serverUrl, createClient, loadTags } = props.props;
  const tags = useTags(loadTags, props.token);
  useEffect(() => {
    const options: ChannelOptions = {
      baseUrl: serverUrl,
      draftId,
      hello: { token: props.token, slot, ...ADVICE },
      onStatus: (status) => {
        // A finished draft's board and report stay readable when the server lets the
        // draft go: the panel keeps what it has instead of showing a "not found" hint.
        // The panel says "Draft over" (true, and it keeps the report) instead of "Not found"
        // or a "Reconnecting" that nothing is trying any more.
        const lost = status.phase === "stopped" && status.reason === "notFound";
        const shown: ChannelStatus =
          finished.current && lost ? { phase: "stopped", reason: "finished", detail: "" } : status;
        store.dispatch({ kind: "status", status: shown, at: Date.now() });
      },
      onMessage: (message) => store.dispatch({ kind: "message", message, heardAt: Date.now() }),
    };
    const made = (createClient ?? ((o: ChannelOptions) => new ChannelClient(o)))(options);
    made.start();
    setClient(made);
    return () => made.stop();
  }, [serverUrl, createClient, draftId, slot, props.token, store]);
  return (
    <LivePanel
      turnSignal={{}}
      theme={siteTheme}
      store={store}
      slot={slot}
      tags={tags}
      onChooseSlot={() => undefined}
      onRetry={() => client?.retry()}
      below={(view, state) => (
        <AdvisedButton
          api={props.api}
          draft={props.draft}
          view={view}
          boardPicks={state.live?.snapshot.picksMade ?? null}
          busy={props.sender.busy}
          onSend={props.sender.send}
        />
      )}
    />
  );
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
      else if (answer.status !== 401 && answer.status !== 403) {
        // A by-hand draft is the person's own record of a real draft: keep it. So is any
        // draft while the server is switched off: it comes back with the server.
        if (mine || answer.message === SERVER_OFF) setTrouble(answer.message);
        else remember(storage, null);
      }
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
  redraw: () => void,
): {
  readonly restartProblem: string | null;
  readonly startAgain: (copy: HandCopy) => void;
  /** Drops the browser's copy: the offer's own button always, a board's "drop" only when
   * the copy is that board's own (another draft's copy is not on screen to be dropped). */
  readonly dropHand: (board?: string) => void;
} {
  const [restartProblem, setRestartProblem] = useState<string | null>(null);
  const dropHand = (board?: string): void => {
    const kept = loadHandCopy(storage);
    if (board === undefined || kept === null || kept.draftId === board) saveHandCopy(storage, null);
    show(null);
    redraw(); // the offer is read from storage: draw it again
  };
  const startAgain = (copy: HandCopy): void => {
    setRestartProblem(null);
    void startPractice(api, { ...copy.settings, picks: copy.entered }).then((answer) => {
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

export function PracticeApp(props: PracticeAppProps): JSX.Element {
  const { api, token, refused, useKey } = useKeyedClient(props);
  const [draft, setDraft] = useState<PracticeState | null>(null);
  const { resuming, lost, setLost, setup, setSetup, trouble, retry } = useResume(
    props.storage,
    api,
    draft,
    setDraft,
  );
  const [gone, endedId] = useGone(props.storage, draft, setLost, setDraft);
  const sender = useSender(api, setDraft, gone);
  const finishedId = draft?.complete === true ? draft.draftId : null;
  useEffect(() => {
    if (finishedId !== null) rememberPracticeDone(props.storage, finishedId, Date.now());
  }, [finishedId]);
  useEffect(() => {
    // The browser's copy follows every change of a by-hand board.
    if (draft === null || !draft.byHand || setup === null) return;
    if (setup.draftId !== null && setup.draftId !== draft.draftId) return;
    saveHandCopy(props.storage, copyOf(draft, setup.settings));
  }, [draft, setup]);
  const show = (next: PracticeState | null, settings?: PracticeSettings): void => {
    remember(props.storage, next?.draftId ?? null);
    if (settings !== undefined) setSetup({ draftId: next?.draftId ?? null, settings });
    // Started for a league: finishing it counts for that league (the Get ready list).
    const league = settings === undefined ? null : leagueOfPractice(settings);
    if (next !== null && league !== null)
      rememberPracticeStart(props.storage, next.draftId, league);
    setLost(null);
    setDraft(next);
  };
  const [, setDropped] = useState(0);
  const { restartProblem, startAgain, dropHand } = useRestart(api, props.storage, show, () =>
    setDropped((n) => n + 1),
  );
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
        token={token}
        resume={{ trouble, retry }}
        restart={{ restartProblem, startAgain, dropHand }}
      />
    );
  }
  if (endedId !== null && endedId === draft.draftId) {
    return <EndedDraft api={api} setup={setup} endedId={endedId} keyForm={keyForm} show={show} />;
  }
  return (
    <ActiveDraft
      props={props}
      token={token}
      draft={draft}
      api={api}
      sender={sender}
      onChange={setDraft}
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
  readonly token: string;
  readonly resume: { readonly trouble: string | null; readonly retry: () => void };
  readonly restart: ReturnType<typeof useRestart>;
}): JSX.Element {
  const { props, api, keyForm, show, lost, carry } = a;
  const { trouble, retry } = a.resume;
  const { restartProblem, startAgain, dropHand } = a.restart;
  const kept = lost ?? leftOver(props.storage);
  return (
    <SetupScreen
      api={api}
      league={props.leagueFromAddress ?? null}
      espn={props.espnFromAddress ?? null}
      app={props}
      token={a.token}
      keyForm={keyForm}
      onStarted={show}
      keptPicks={kept?.entered.length ?? 0}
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
      {kept === null || trouble !== null ? null : (
        <RestartOffer
          copy={kept}
          problem={restartProblem}
          onRestart={startAgain}
          onDrop={() => dropHand()}
        />
      )}
    </SetupScreen>
  );
}

/** The draft being played: the board to pick on (or enter picks on) and the advice. */
function ActiveDraft(a: {
  readonly props: PracticeAppProps;
  readonly token: string;
  readonly draft: PracticeState;
  readonly api: Client;
  readonly sender: Sender;
  readonly onChange: (draft: PracticeState) => void;
  readonly onNew: () => void;
  readonly onDrop: () => void;
  readonly onGone: (status: number) => void;
  readonly keyForm: ComponentChildren;
}): JSX.Element {
  const { draft, api, sender } = a;
  // A new draft opens at the top, where the advice is (the setup form was scrolled down on
  // a phone). Once per draft: never again on a pick, so the page doesn't move under a finger.
  // Focus goes to the draft's heading (without scrolling, so the scroll above wins): the
  // page the person was on is gone, and focus must not fall to the top of the document.
  useEffect(() => {
    window.scrollTo(0, 0);
    if (!draft.byHand) document.getElementById(HEADING_ID)?.focus({ preventScroll: true });
  }, [draft.draftId]);
  // The advice comes first in the page, so a keyboard reaches the recommended pick before the
  // list of players; on a computer the grid still puts it in the right-hand column.
  return (
    <DraftPlayers place="left">
      <div class="otp-draft">
        <div class="otp-advice">
          <Advice
            props={a.props}
            token={a.token}
            draft={draft}
            api={api}
            sender={sender}
            onGone={a.onGone}
          />
        </div>
        {draft.byHand ? (
          <HandBoard
            api={api}
            draft={draft}
            onNew={a.onDrop}
            sender={sender}
            onGone={a.onGone}
            keyForm={a.keyForm}
          />
        ) : (
          <Board
            api={api}
            draft={draft}
            onChange={a.onChange}
            onNew={a.onNew}
            onGone={a.onGone}
            sender={sender}
            keyForm={a.keyForm}
          />
        )}
      </div>
    </DraftPlayers>
  );
}

/** The page's draft is gone from the server (a restart, three idle hours, or the same
 * account starting others elsewhere): one card, and a way to go on. */
function EndedDraft(props: {
  readonly api: Client;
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
      keyForm={props.keyForm}
      onStarted={onStarted}
      keptPicks={0}
      hideForm
    >
      <section class="otp-restart otp-ended" role="status" aria-label="Practice draft ended">
        <h2>This practice draft has ended</h2>
        <p>
          A practice draft is let go after a restart, after three hours with nothing picked, or when
          the same account starts others elsewhere.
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
  const kept = loadHandCopy(storage);
  return kept !== null && kept.complete !== true && kept.entered.length > 0 ? kept : null;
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

/** The first screen: the league to practice in (and, after a lost by-hand draft, the offer
 * to start it again). */
function SetupScreen(props: {
  readonly api: Client;
  readonly league: string | null;
  readonly espn: string | null;
  /** The page's own settings (storage, server, fetch) for the "Your league" bar. */
  readonly app?: PracticeAppProps;
  readonly token?: string;
  readonly keyForm: ComponentChildren;
  readonly onStarted: (draft: PracticeState, settings: PracticeSettings) => void;
  readonly keptPicks: number;
  readonly hideForm?: boolean;
  readonly children: ComponentChildren;
}): JSX.Element {
  const [setup, setSetup] = useState(() =>
    props.app === undefined ? null : loadSetupWithLeague(props.app.storage),
  );
  return (
    <div class="ots-frame">
      <PageHeader
        page="practice"
        {...(props.hideForm === true
          ? {}
          : {
              line: "A whole draft against computer teams, with the same help as on draft night.",
            })}
      />
      <div class="otp-setup-wrap">
        <SignInRanOut />
        {props.children}
        {props.hideForm === true || props.app === undefined || setup === null ? null : (
          <>
            <LeagueBar
              setup={setup}
              onChange={setSetup}
              storage={props.app.storage}
              serverUrl={props.app.serverUrl}
              token={props.token ?? ""}
              fetch={props.app.fetch}
              note="Leave the draft spot empty to be drawn one at random."
            />
            <SetupForm
              api={props.api}
              setup={setup}
              league={props.league}
              espn={props.espn}
              onStarted={props.onStarted}
              keptPicks={props.keptPicks}
            />
          </>
        )}
        {props.keyForm}
      </div>
      <SiteFooter />
    </div>
  );
}
