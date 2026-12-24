/**
 * The practice page (`/app/practice/`): a whole draft against computer leaguemates.
 *
 * The person chooses a league (settings, or their Sleeper league and their team in
 * it); the server holds the draft and drafts for every other seat with the pick model,
 * each Sleeper leaguemate starting from their own past drafts. The person picks from
 * the list on the left; on the right is the same panel as in a live draft (who to take,
 * who will last, and the draft report at the end), on the draft's live channel.
 */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import { ChannelClient, type ChannelOptions } from "../core/channel";
import { DraftStore } from "../core/state";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { LivePanel } from "../ui/LivePanel";
import { PageHeader } from "../site/PageHeader";
import { rememberPracticeDone, rememberPracticeStart } from "../site/ready";
import { SiteFooter } from "../ui/SiteNav";
import { practiceState, type Client, type PracticeFetch, type PracticeState } from "./load";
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
const PRACTICE_ID = /^practice-[0-9a-f]{32}$/;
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

export function PracticeApp(props: PracticeAppProps): JSX.Element {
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
  const [draft, setDraft] = useState<PracticeState | null>(null);
  const sender = useSender(api, (next) => setDraft(next));
  const [resuming, setResuming] = useState(() => rememberedDraft(props.storage) !== null);
  // Run again for a new key: a draft the server refused to show is still remembered.
  useEffect(() => {
    const saved = rememberedDraft(props.storage);
    if (saved === null || draft !== null) return;
    void practiceState(api, saved).then((answer) => {
      if (answer.ok) setDraft(answer.value);
      else if (answer.status !== 401 && answer.status !== 403) remember(props.storage, null);
      setResuming(false);
    });
  }, [token]);
  const show = (next: PracticeState | null): void => {
    remember(props.storage, next?.draftId ?? null);
    setDraft(next);
  };
  const finished = draft?.complete === true ? draft.draftId : null;
  // A finished practice draft counts for the league it was started for (Get ready list).
  useEffect(() => {
    if (finished !== null) rememberPracticeDone(props.storage, finished, Date.now());
  }, [finished]);
  if (resuming) return <p class="otp-wait">Finding your practice draft…</p>;
  if (draft === null) {
    return (
      <div class="ots-frame">
        <PageHeader page="practice" />
        <div class="otp-setup-wrap">
          <SetupForm
            api={api}
            onStarted={(started, league) => {
              if (league !== null) rememberPracticeStart(props.storage, started.draftId, league);
              show(started);
            }}
          />
          {refused && <KeyForm wrongKey={token !== ""} onKey={useKey} />}
        </div>
        <SiteFooter />
      </div>
    );
  }
  return (
    <div class="otp-draft">
      <Board
        api={api}
        draft={draft}
        onChange={setDraft}
        onNew={() => show(null)}
        sender={sender}
        keyForm={refused && <KeyForm wrongKey={token !== ""} onKey={useKey} />}
      />
      <div class="otp-advice">
        <Advice props={props} token={token} draft={draft} api={api} sender={sender} />
      </div>
    </div>
  );
}
