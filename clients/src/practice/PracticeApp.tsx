/**
 * The practice page (`/app/practice/`): a whole draft against computer leaguemates.
 *
 * The person chooses a league (settings, or their Sleeper league and their team in
 * it); the server holds the draft and drafts for every other seat with the pick model,
 * each Sleeper leaguemate starting from their own past drafts. The person picks from
 * the list on the left; on the right is the same panel as in a live draft (who to take,
 * who will last, and the draft report at the end), on the draft's live channel.
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import { ChannelClient, type ChannelOptions } from "../core/channel";
import { DraftStore } from "../core/state";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { LivePanel } from "../ui/LivePanel";
import { PageHeader } from "../site/PageHeader";
import { SiteFooter } from "../ui/SiteNav";
import {
  practiceState,
  startPractice,
  type Client,
  type PracticeFetch,
  type PracticeSettings,
  type PracticeState,
} from "./load";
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
import { KeyForm } from "../site/KeyForm";
import { SetupForm } from "./Setup";

export interface PracticeAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: PracticeFetch;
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
}): JSX.Element {
  const { draftId, slot } = props.draft;
  const store = useMemo(() => new DraftStore(), [draftId]);
  const [client, setClient] = useState<{ retry(): void } | null>(null);
  const { serverUrl, createClient } = props.props;
  useEffect(() => {
    const options: ChannelOptions = {
      baseUrl: serverUrl,
      draftId,
      hello: { token: props.token, slot, ...ADVICE },
      onStatus: (status) => store.dispatch({ kind: "status", status, at: Date.now() }),
      onMessage: (message) => store.dispatch({ kind: "message", message, heardAt: Date.now() }),
    };
    const made = (createClient ?? ((o: ChannelOptions) => new ChannelClient(o)))(options);
    made.start();
    setClient(made);
    return () => made.stop();
  }, [serverUrl, createClient, draftId, slot, props.token, store]);
  return (
    <LivePanel
      store={store}
      slot={slot}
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

/** Finds the draft this browser was last in (a by-hand draft the server lost is offered
 * again from the picks the browser kept). Runs again for a new key: a draft the server
 * refused to show is still remembered. */
function useResume(
  storage: TextStore,
  api: Client,
  draft: PracticeState | null,
  setDraft: (draft: PracticeState) => void,
): {
  readonly resuming: boolean;
  readonly lost: HandCopy | null;
  readonly setLost: (copy: HandCopy | null) => void;
  readonly setup: PracticeSettings | null;
  readonly setSetup: (settings: PracticeSettings) => void;
} {
  const [setup, setSetup] = useState<PracticeSettings | null>(
    () => loadHandCopy(storage)?.settings ?? null,
  );
  // A by-hand draft the server no longer has, and the picks this browser kept of it.
  const [lost, setLost] = useState<HandCopy | null>(null);
  const [resuming, setResuming] = useState(() => rememberedDraft(storage) !== null);
  useEffect(() => {
    const saved = rememberedDraft(storage);
    if (saved === null || draft !== null) return;
    void practiceState(api, saved).then((answer) => {
      const kept = loadHandCopy(storage);
      if (answer.ok) setDraft(answer.value);
      else if (answer.status !== 401 && answer.status !== 403) {
        // A by-hand draft is the person's own record of a real draft: keep it.
        if (kept !== null && kept.draftId === saved) setLost(kept);
        else remember(storage, null);
      }
      setResuming(false);
    });
  }, [api.token]);
  return { resuming, lost, setLost, setup, setSetup };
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

export function PracticeApp(props: PracticeAppProps): JSX.Element {
  const { api, token, refused, useKey } = useKeyedClient(props);
  const [draft, setDraft] = useState<PracticeState | null>(null);
  const sender = useSender(api, (next) => setDraft(next));
  const { resuming, lost, setLost, setup, setSetup } = useResume(
    props.storage,
    api,
    draft,
    setDraft,
  );
  const [restartProblem, setRestartProblem] = useState<string | null>(null);
  // The browser's copy follows every change of a by-hand board.
  useEffect(() => {
    if (draft === null || !draft.byHand || setup === null) return;
    saveHandCopy(props.storage, copyOf(draft, setup));
  }, [draft, setup]);
  const show = (next: PracticeState | null, settings?: PracticeSettings): void => {
    remember(props.storage, next?.draftId ?? null);
    if (next === null || !next.byHand) saveHandCopy(props.storage, null);
    if (settings !== undefined) setSetup(settings);
    setLost(null);
    setDraft(next);
  };
  const startAgain = (copy: HandCopy): void => {
    setRestartProblem(null);
    void startPractice(api, { ...copy.settings, picks: copy.entered }).then((answer) => {
      if (answer.ok) show(answer.value, copy.settings);
      else setRestartProblem(answer.message);
    });
  };
  if (resuming) return <p class="otp-wait">Finding your practice draft…</p>;
  const keyForm = refused && <KeyForm wrongKey={token !== ""} onKey={useKey} />;
  if (draft === null) {
    return (
      <SetupScreen api={api} keyForm={keyForm} onStarted={show}>
        {lost === null ? null : (
          <RestartOffer copy={lost} problem={restartProblem} onRestart={startAgain} />
        )}
      </SetupScreen>
    );
  }
  return (
    <div class="otp-draft">
      {draft.byHand ? (
        <HandBoard
          api={api}
          draft={draft}
          onNew={() => show(null)}
          sender={sender}
          keyForm={keyForm}
        />
      ) : (
        <Board
          api={api}
          draft={draft}
          onChange={setDraft}
          onNew={() => show(null)}
          sender={sender}
          keyForm={keyForm}
        />
      )}
      <div class="otp-advice">
        <Advice props={props} token={token} draft={draft} api={api} sender={sender} />
      </div>
    </div>
  );
}

/** The first screen: the league to practice in (and, after a lost by-hand draft, the offer
 * to start it again). */
function SetupScreen(props: {
  readonly api: Client;
  readonly keyForm: ComponentChildren;
  readonly onStarted: (draft: PracticeState, settings: PracticeSettings) => void;
  readonly children: ComponentChildren;
}): JSX.Element {
  return (
    <div class="ots-frame">
      <PageHeader page="practice" />
      <div class="otp-setup-wrap">
        {props.children}
        <SetupForm api={props.api} onStarted={props.onStarted} />
        {props.keyForm}
      </div>
      <SiteFooter />
    </div>
  );
}
