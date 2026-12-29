/**
 * Check a trade without a league: name the players on both sides, and see who gets more
 * in a league like "Your league". Naming the rest of your team makes it the change to
 * your best lineup. Read-only: it never proposes or sends a trade.
 */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import type { FoundPlayer, TradeCheckOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { Failure, KeepersFetch } from "../keepers/ask";
import { KeyForm, SignInRanOut } from "../site/KeyForm";
import { LeagueBar } from "../site/LeagueBar";
import { loadSetup, type LeagueSetup } from "../site/league-setup";
import { PageHeader } from "../site/PageHeader";
import { SiteFooter } from "../ui/SiteNav";
import { Answer } from "./Answer";
import { takeTrade } from "./carry";
import { checkTrade, MAX_SIDE, requestBody } from "./load";
import { Picker, type Finder } from "./Picker";

const LINE = "No league needed: name the players and see who gets more.";
const MAX_TEAM = 25;

export interface TradeCheckProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: KeepersFetch;
}

type Result =
  | { readonly state: "idle" }
  | { readonly state: "working" }
  | { readonly state: "ok"; readonly answer: TradeCheckOut }
  | { readonly state: "problem"; readonly message: string };

type Players = readonly FoundPlayer[];
const ids = (players: Players): string[] => players.map((p) => p.playerId);

/** The two sides, your other players, and the newest question's answer: a change to any
 * of them hides it. */
function useCheck(props: TradeCheckProps, finder: Finder, setup: LeagueSetup) {
  const [carried] = useState(() => takeTrade(props.storage));
  const [give, setGive] = useState<Players>(carried.give);
  const [get, setGet] = useState<Players>(carried.get);
  const [team, setTeam] = useState<Players>([]);
  const body = requestBody(setup, ids(give), ids(get), ids(team));
  const question = JSON.stringify(body);
  const [asked, setAsked] = useState<{ readonly question: string; readonly result: Result }>();
  const latest = useRef(0);
  const run = (): void => {
    const mine = ++latest.current;
    const show = (result: Result): void => setAsked({ question, result });
    show({ state: "working" });
    void checkTrade(props.fetch, props.serverUrl, finder.token, body).then((loaded) => {
      if (mine !== latest.current) return;
      if (loaded.kind === "ok") {
        finder.onKeyProblem(null);
        show({ state: "ok", answer: loaded.value });
      } else if (loaded.kind === "needs-key") {
        finder.onKeyProblem(loaded);
        show({ state: "idle" });
      } else {
        show({ state: "problem", message: loaded.message });
      }
    });
  };
  const result: Result = asked?.question === question ? asked.result : { state: "idle" };
  return { give, setGive, get, setGet, team, setTeam, result, run };
}

function Trade(
  props: TradeCheckProps & { readonly finder: Finder; readonly setup: LeagueSetup },
): JSX.Element {
  const { finder } = props;
  const { give, setGive, get, setGet, team, setTeam, result, run } = useCheck(
    props,
    finder,
    props.setup,
  );
  const ready = give.length > 0 && get.length > 0;
  return (
    <>
      <section class="ots-card" aria-label="The trade">
        <div class="ottc-two">
          <Picker
            finder={finder}
            title="You give"
            label="Add a player you give"
            picked={give}
            most={MAX_SIDE}
            onChange={setGive}
          />
          <Picker
            finder={finder}
            title="You get"
            label="Add a player you get"
            picked={get}
            most={MAX_SIDE}
            onChange={setGet}
          />
        </div>
        <details class="ottc-team">
          <summary>Add your team for a better answer</summary>
          <Picker
            finder={finder}
            title="The rest of your team"
            label="Add a player you keep"
            picked={team}
            most={MAX_TEAM}
            onChange={setTeam}
          />
        </details>
      </section>
      <section class="ots-card" aria-labelledby="ottc-result" aria-live="polite">
        <h2 id="ottc-result">The answer</h2>
        <button type="button" class="ot-btn" data-kind="primary" disabled={!ready} onClick={run}>
          {result.state === "working" ? "Working it out…" : "Check the trade"}
        </button>
        {!ready && <p class="otl-note">Add at least one player to each side.</p>}
        {result.state === "problem" && (
          <p class="otd-problem" role="alert">
            {result.message}
          </p>
        )}
        {result.state === "ok" && <Answer answer={result.answer} />}
      </section>
      <p class="otl-note ottc-dynasty">
        For draft picks and future years, use <a href="/app/dynasty/">Dynasty trades</a>.
      </p>
    </>
  );
}

export function TradeCheckApp(props: TradeCheckProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState(() => loadSetup(storage));
  const [needsKey, setNeedsKey] = useState<Failure | null>(null);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setSetup(loadSetup(storage));
    setToken(key);
    setNeedsKey(null);
  };
  const finder = {
    serverUrl: props.serverUrl,
    fetch: props.fetch,
    token,
    onKeyProblem: setNeedsKey,
  };
  return (
    <div class="ots-frame">
      <PageHeader page={null} heading="Trade check" help="tradecheck" line={LINE} />
      <SignInRanOut />
      <div class="ots-page">
        <LeagueBar
          setup={setup}
          onChange={setSetup}
          storage={storage}
          serverUrl={props.serverUrl}
          token={token}
          fetch={props.fetch}
        />
        {needsKey?.kind === "needs-key" && <KeyForm wrongKey={needsKey.wrongKey} onKey={useKey} />}
        <Trade {...props} finder={finder} setup={setup} />
      </div>
      <SiteFooter from="trade-check" />
    </div>
  );
}
