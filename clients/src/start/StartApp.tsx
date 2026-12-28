/**
 * "Who should I start?" (issue #2137): two to four players by name, how your league
 * scores, and this week's answer. No league is read and nothing is kept: the question is in
 * the page's address, so it can be sent to someone.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { FoundPlayer } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { Failure, KeepersFetch } from "../keepers/load";
import { Loading } from "../league/Loading";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { Answer } from "./Answer";
import { askStart, MOST, parseAddress, toAddress, type Choice, type StartOut } from "./load";
import { Players } from "./Players";
import { Scoring } from "./Scoring";

/** How long to wait before asking again for a forecast still being read. */
const RAIN_AGAIN_MS = 4000;

export interface StartAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: KeepersFetch;
  /** The page's query string: the question. */
  readonly search?: string;
  /** Puts the question into the page's address (`""`: none). */
  readonly onAddress: (query: string) => void;
}

type Got =
  | { readonly question: string; readonly answer: StartOut }
  | { readonly question: string; readonly problem: string };

/** The answer to `choice`: only the one asked for it is ever shown. */
function useAnswer(
  props: StartAppProps,
  token: string,
  choice: Choice,
  waiting: boolean,
  onLock: (failure: Failure) => void,
) {
  const { fetch, serverUrl } = props;
  const [got, setGot] = useState<Got | null>(null);
  const [attempt, setAttempt] = useState(0);
  const question = `${toAddress(choice)}|${token}`;
  const asks = choice.players.length > 0 && !waiting;
  useEffect(() => {
    if (!asks) return undefined;
    let live = true;
    let again: ReturnType<typeof setTimeout> | undefined;
    const run = (first: boolean): void => {
      void askStart(fetch, serverUrl, token, choice).then((result) => {
        if (!live) return;
        if (result.kind === "needs-key") return void onLock(result);
        if (result.kind === "problem") return void setGot({ question, problem: result.message });
        setGot({ question, answer: result.value });
        if (first && result.value.rainPending) again = setTimeout(run, RAIN_AGAIN_MS, false);
      });
    };
    run(true);
    return () => {
      live = false;
      clearTimeout(again);
    };
  }, [question, asks, attempt]);
  return {
    got: asks && got?.question === question ? got : null,
    loading: asks && got?.question !== question,
    retry: (): void => {
      setGot(null);
      setAttempt((n) => n + 1);
    },
  };
}

export function StartApp(props: StartAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [choice, setChoice] = useState(() => parseAddress(props.search ?? ""));
  const [picked, setPicked] = useState<Readonly<Record<string, FoundPlayer>>>({});
  const [needsKey, setNeedsKey] = useState<Failure | null>(null);
  const signedOut = useSignedOut(token, needsKey !== null);
  const answer = useAnswer(props, token, choice, signedOut, setNeedsKey);
  const change = (next: Choice): void => {
    setChoice(next);
    props.onAddress(toAddress(next));
  };
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setNeedsKey(null);
  };
  if (signedOut) {
    const wrongKey = needsKey?.kind === "needs-key" && needsKey.wrongKey;
    return <SignInPage page="start" wrongKey={wrongKey} onKey={useKey} />;
  }
  const out = answer.got !== null && "answer" in answer.got ? answer.got.answer : null;
  return (
    <div class="ots-frame">
      <PageHeader page={null} heading="Who to start" help="start" line="No league needed." />
      {out !== null && <Answer out={out} />}
      {answer.loading && <Loading shape="rows">Working it out…</Loading>}
      {answer.got !== null && "problem" in answer.got && (
        <Problem what="the answer" message={answer.got.problem} onRetry={answer.retry} />
      )}
      <Players
        choice={choice}
        rows={out?.players ?? []}
        picked={picked}
        serverUrl={props.serverUrl}
        token={token}
        fetch={props.fetch}
        onKeyProblem={setNeedsKey}
        onAdd={(found) => {
          setPicked((was) => ({ ...was, [found.playerId]: found }));
          if (choice.players.length < MOST && !choice.players.includes(found.playerId)) {
            change({ ...choice, players: [...choice.players, found.playerId] });
          }
        }}
        onRemove={(id) => change({ ...choice, players: choice.players.filter((p) => p !== id) })}
      />
      <Scoring choice={choice} onChange={change} />
      <SiteFooter from="start" />
    </div>
  );
}
