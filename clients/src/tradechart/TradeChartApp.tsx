/**
 * Trade values: every player's number to browse, the two sides of a trade, and the trade
 * check's answer in one place (issue #3009). Read-only: it never proposes or sends a trade.
 */
import type { JSX } from "preact";
import { PlayerOpener } from "../player/Tap";
import { useState } from "preact/hooks";

import type { TradeChartOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { Failure, KeepersFetch } from "../keepers/ask";
import { loadChoice } from "../league/choice";
import { KeyForm, SignInRanOut } from "../site/KeyForm";
import { LeagueBar } from "../site/LeagueBar";
import { loadSetup, type LeagueSetup } from "../site/league-setup";
import { PageHeader } from "../site/PageHeader";
import { EmptyState } from "../site/PageTitle";
import { Problem } from "../site/Problem";
import { Loading } from "../league/Loading";
import { SiteFooter } from "../ui/SiteNav";
import type { Finder } from "../tradecheck/Picker";
import { Listing } from "./Listing";
import { rulesWords, weeksWords, type ChartLoaded } from "./load";
import { Sides } from "./Sides";
import { useTrade, type Trade } from "./trade";
import { useChart, useMarked } from "./use";

const LINE = "One number for every player, and who gets more in a trade.";

export interface TradeChartProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: KeepersFetch;
}

/** The values to browse, or the reason there are none just now. */
function Values(props: {
  readonly loaded: ChartLoaded | null;
  readonly chart: TradeChartOut | null;
  readonly trade: Trade;
  readonly setup: LeagueSetup;
  readonly onRetry: () => void;
}): JSX.Element | null {
  const { loaded, chart, trade } = props;
  if (loaded === null) return <Loading shape="rows">Working out the values…</Loading>;
  if (loaded.kind === "closed") {
    return (
      <p class="ots-card" role="alert">
        {loaded.message}
      </p>
    );
  }
  if (loaded.kind === "problem") {
    return (
      <Problem page what="the trade values" message={loaded.message} onRetry={props.onRetry} />
    );
  }
  if (chart === null) return null;
  const rules = rulesWords(props.setup);
  return (
    <>
      {rules !== null && <p class="otl-note">{rules}</p>}
      {chart.players.length === 0 ? (
        <EmptyState>
          <p>There are no values to show for these weeks.</p>
        </EmptyState>
      ) : (
        <Listing players={chart.players} rows={trade} />
      )}
      {chart.late && <p class="otl-note">Most leagues don't trade any more.</p>}
      <p class="otl-note">
        Values are for {weeksWords(chart.weeksCounted)}, in your scoring. 100 is the best player and
        0 is no better than a free pickup. Kickers and defenses aren't on the chart.
        {chart.players.every((p) => p.change === null) &&
          " Changes since last week show once there is a week to compare with."}
      </p>
    </>
  );
}

function Page(
  props: TradeChartProps & {
    readonly loaded: ChartLoaded | null;
    readonly setup: LeagueSetup;
    readonly finder: Finder;
    readonly onRetry: () => void;
  },
): JSX.Element {
  const { loaded, setup, finder } = props;
  const found = loaded?.kind === "ok" ? loaded.value : null;
  const players = useMarked(props, finder.token, setup, found?.players ?? []);
  const chart = found === null ? null : { ...found, players: [...players] };
  const trade = useTrade(chart?.players ?? null, props.storage);
  return (
    <>
      <Sides trade={trade} chart={chart} setup={setup} finder={finder} />
      <Values loaded={loaded} chart={chart} trade={trade} setup={setup} onRetry={props.onRetry} />
      <p class="otl-note ottb-more">
        For draft picks and future years, use <a href="/app/dynasty/">Dynasty trades</a>.
      </p>
    </>
  );
}

export function TradeChartApp(props: TradeChartProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState(() => loadSetup(storage));
  const [choice] = useState(() => loadChoice(storage));
  const [attempt, setAttempt] = useState(0);
  const [needsKey, setNeedsKey] = useState<Failure | null>(null);
  const loaded = useChart(props, token, setup, choice, attempt);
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
  const locked = loaded?.kind === "needs-key" ? loaded : needsKey;
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PageHeader page={null} heading="Trade values" help="tradechart" line={LINE} />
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
          {locked?.kind === "needs-key" && <KeyForm wrongKey={locked.wrongKey} onKey={useKey} />}
          <Page
            {...props}
            loaded={loaded}
            setup={setup}
            finder={finder}
            onRetry={() => setAttempt((n) => n + 1)}
          />
        </div>
        <SiteFooter from="trade-chart" />
      </PlayerOpener>
    </div>
  );
}
