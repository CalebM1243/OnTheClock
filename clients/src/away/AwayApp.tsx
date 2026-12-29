/**
 * "Can't make your draft" (issue #2976), at `/app/away/`: what to type into ESPN or
 * Sleeper beforehand, made only from My plan and My list, with a box to tick for each line.
 * The app sets nothing on either site.
 */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import type { BoardOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { tagsById, type PlayerTag } from "../core/tags";
import { loadBoard, type BoardFetch, type Result } from "../board/load";
import type { PlanServer } from "../board/plan/load";
import { leagueKey as planKey } from "../board/plan/model";
import { PLAN_CHANGED, usePlan } from "../board/plan/use-plan";
import { leaguePage, platformLink } from "../league/platform-link";
import { Empty } from "../site/Empty";
import { LeagueBar } from "../site/LeagueBar";
import { Loading } from "../league/Loading";
import { loadSetupWithLeague } from "../site/league-link";
import { boardFormat, type LeagueSetup } from "../site/league-setup";
import { namedLeague } from "../site/named-league";
import { sourceIsDynasty } from "../site/league-kind";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { leagueKey, loadReady, onReadySaved, type Facts } from "../site/ready";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { entries, type Lines } from "./model";
import { Yours } from "./Yours";

export interface AwayProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: BoardFetch;
  readonly loadTags: (token: string) => Promise<readonly PlayerTag[] | null>;
  readonly now?: () => number;
}

const DAY = 86_400_000;

/** Why this page is not for the league, or "". */
export function notFor(
  setup: LeagueSetup,
  facts: Facts | undefined,
  dynasty: boolean,
  now: number,
): string {
  const { kind } = setup.source;
  if (kind === "typed") return "Choose your league above to set up its draft.";
  if (kind === "yahoo") return "This page is for ESPN and Sleeper leagues, not Yahoo.";
  if (setup.auction) return "This page is for snake drafts, and yours is an auction.";
  if (dynasty) return "This page is for redraft leagues, not dynasty ones.";
  const date = facts?.dateMs ?? null;
  if (facts?.drafted === true || (date !== null && now > date + DAY)) {
    return "Your draft is over, so there is nothing to set up.";
  }
  return "";
}

/** The person's tags: `null` while they are on the way, `false` when they can't be read. */
function useListTags(
  load: AwayProps["loadTags"],
  token: string,
  attempt: number,
): ReadonlyMap<string, PlayerTag> | null | false {
  const [tags, setTags] = useState<ReadonlyMap<string, PlayerTag> | null | false>(null);
  useEffect(() => {
    let live = true;
    setTags(null);
    void load(token)
      .catch(() => null)
      .then((read) => {
        if (live) setTags(read === null ? false : tagsById(read));
      });
    return () => {
      live = false;
    };
  }, [token, attempt]);
  return tags;
}

function useBoardOf(
  props: AwayProps,
  token: string,
  setup: LeagueSetup,
  attempt: number,
): Result<BoardOut> | null {
  const { fetch, serverUrl } = props;
  const [board, setBoard] = useState<Result<BoardOut> | null>(null);
  const format = boardFormat(setup);
  const asked = JSON.stringify(format);
  useEffect(() => {
    let live = true;
    setBoard(null);
    void loadBoard(fetch, serverUrl, token, format).then((result) => {
      if (live) setBoard(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, asked, attempt]);
  return board;
}

/** What is kept of the league's draft, read again when the league bar saves it. */
function useFacts(storage: TextStore, setup: LeagueSetup): Facts | undefined {
  const [, setSaved] = useState(0);
  useEffect(() => onReadySaved(() => setSaved((n) => n + 1)), []);
  const key = leagueKey(setup.source);
  return key === null ? undefined : loadReady(storage).facts[key];
}

interface Read {
  readonly lines: Lines | null;
  readonly failed: string;
  readonly needsKey: boolean;
  readonly wrongKey: boolean;
  readonly plan: ReturnType<typeof usePlan>;
  readonly retry: () => void;
}

/** My plan, My list and the board that names the players: `lines` once all three are in. */
function useLines(props: AwayProps, token: string, setup: LeagueSetup): Read {
  const [attempt, setAttempt] = useState(0);
  const board = useBoardOf(props, token, setup, attempt);
  const tags = useListTags(props.loadTags, token, attempt);
  const plan = usePlan(
    { fetch: props.fetch, serverUrl: props.serverUrl, token },
    planKey(setup.source),
  );
  const players = board?.kind === "ok" ? board.value.players : null;
  const lines = useMemo(
    () => (players && tags && plan.rounds ? entries(plan.rounds, tags, players) : null),
    [players, tags, plan.rounds],
  );
  const failed =
    board !== null && board.kind === "problem"
      ? board.message
      : tags === false
        ? "We couldn't read My list. Try again in a minute."
        : plan.rounds === null
          ? plan.said
          : "";
  return {
    lines,
    failed,
    needsKey: board?.kind === "needs-key",
    wrongKey: board?.kind === "needs-key" && board.wrongKey,
    plan,
    retry: () => {
      setAttempt((n) => n + 1);
      window.dispatchEvent(new Event(PLAN_CHANGED));
    },
  };
}

export function AwayApp(props: AwayProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState<LeagueSetup>(() => loadSetupWithLeague(storage));
  const read = useLines(props, token, setup);
  const facts = useFacts(storage, setup);
  const now = (props.now ?? Date.now)();
  const signedOut = useSignedOut(token, read.needsKey);
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setSetup(loadSetupWithLeague(storage));
      setToken(key);
    };
    return <SignInPage page="away" wrongKey={read.wrongKey} onKey={useKey} />;
  }
  const why = notFor(setup, facts, sourceIsDynasty(storage, setup.source), now);
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        heading="Can't make your draft"
        help="away"
        line="Your list to type into ESPN or Sleeper."
      />
      <LeagueBar
        setup={setup}
        onChange={setSetup}
        storage={storage}
        serverUrl={props.serverUrl}
        token={token}
        fetch={props.fetch}
      />
      {why !== "" ? (
        <Empty heading={setup.source.kind === "typed" ? "No league chosen" : "Nothing to set up"}>
          {why}
        </Empty>
      ) : (
        <Page
          key={leagueKey(setup.source)}
          server={{ fetch: props.fetch, serverUrl: props.serverUrl, token }}
          read={read}
          setup={setup}
          facts={facts}
          storage={storage}
          now={now}
        />
      )}
      <SiteFooter />
    </div>
  );
}

function Page(props: {
  readonly read: Read;
  readonly setup: LeagueSetup;
  readonly facts: Facts | undefined;
  readonly storage: TextStore;
  readonly now: number;
  readonly server: PlanServer;
}): JSX.Element {
  const { read, setup } = props;
  if (read.failed !== "") {
    return <Problem page what="your list" message={read.failed} onRetry={read.retry} />;
  }
  if (read.lines === null) return <Loading shape="rows">Making your list…</Loading>;
  const { source } = setup;
  if (source.kind !== "espn" && source.kind !== "sleeper") return <></>;
  return (
    <Yours
      {...props}
      site={source.kind}
      league={namedLeague(source, props.storage)}
      lines={read.lines}
      rounds={read.plan.rounds ?? []}
      link={
        source.kind === "espn" ? platformLink("espn", source.id) : leaguePage("sleeper", source.id)
      }
    />
  );
}
