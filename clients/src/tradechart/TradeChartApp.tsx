/**
 * The trade chart: one number for every player, so two sides of a trade can be added up.
 * Read-only: it never proposes or sends a trade.
 */
import type { JSX } from "preact";
import { PlayerOpener } from "../player/Tap";
import { useEffect, useState } from "preact/hooks";

import type { ChartPlayer, TradeChartOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { KeepersFetch } from "../keepers/ask";
import { loadChoice } from "../league/choice";
import { inAddress } from "../site/keep-choice";
import { KeyForm, SignInRanOut } from "../site/KeyForm";
import { LeagueBar } from "../site/LeagueBar";
import { loadSetup, type LeagueSetup } from "../site/league-setup";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { Loading } from "../league/Loading";
import { SiteFooter } from "../ui/SiteNav";
import { Listing } from "./Listing";
import { weeksWords } from "./load";
import type { Side } from "./Rows";
import { Sides } from "./Sides";
import { useChart, useMarked } from "./use";

const LINE = "One number for every player: add up both sides of a trade.";
const MOST = 5;

export interface TradeChartProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: KeepersFetch;
}

type Picked = Readonly<Record<Side, readonly string[]>>;
const EMPTY: Picked = { give: [], get: [] };

/** The players an address names for the two sides; what makes no sense is left out. */
export function sidesIn(search: string): Picked {
  const query = new URLSearchParams(search);
  const ids = (side: Side): string[] =>
    (query.get(side) ?? "").split(",").filter((id) => /^[\w-]{1,12}$/.test(id));
  const give = [...new Set(ids("give"))].slice(0, MOST);
  const get = [...new Set(ids("get"))].filter((id) => !give.includes(id)).slice(0, MOST);
  return { give, get };
}

/** The two sides: a tap puts a player on one, takes him off it, or moves him across. */
function useSides(players: readonly ChartPlayer[]) {
  const [picked, setPicked] = useState<Picked>(() => sidesIn(location.search));
  useEffect(() => {
    inAddress({ give: picked.give.join(",") || null, get: picked.get.join(",") || null });
  }, [picked]);
  const byId = new Map(players.map((p) => [p.playerId, p]));
  const side = (which: Side): ChartPlayer[] => picked[which].flatMap((id) => byId.get(id) ?? []);
  const give = side("give");
  const get = side("get");
  const sideOf = (id: string): Side | null =>
    picked.give.includes(id) ? "give" : picked.get.includes(id) ? "get" : null;
  const onPut = (player: ChartPlayer, to: Side): void => {
    const id = player.playerId;
    const without = (ids: readonly string[]): string[] => ids.filter((x) => x !== id);
    setPicked((was) => {
      const next = { give: without(was.give), get: without(was.get) };
      if (!was[to].includes(id)) next[to].push(id);
      return next;
    });
  };
  const full = { give: give.length >= MOST, get: get.length >= MOST };
  return { give, get, sideOf, onPut, full, clear: () => setPicked(EMPTY) };
}

function Chart(
  props: TradeChartProps & {
    readonly chart: TradeChartOut;
    readonly setup: LeagueSetup;
    readonly token: string;
  },
): JSX.Element {
  const players = useMarked(props, props.token, props.setup, props.chart.players);
  const chart = { ...props.chart, players: [...players] };
  const sides = useSides(players);
  return (
    <>
      <Sides {...props} chart={chart} sides={sides} />
      {chart.late && <p class="otl-note">Most leagues don't trade any more.</p>}
      <p class="otl-note">
        Values are for {weeksWords(chart.weeksCounted)}, in your scoring. 100 is the best player and
        0 is no better than a free pickup. Kickers and defenses aren't on the chart.
        {chart.players.every((p) => p.change === null) &&
          " Changes since last week show once there is a week to compare with."}
      </p>
      <Listing players={players} rows={sides} />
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
  const loaded = useChart(props, token, setup, choice, attempt);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setSetup(loadSetup(storage));
    setToken(key);
  };
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PageHeader page={null} heading="Trade chart" help="tradechart" line={LINE} />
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
          {loaded === null && <Loading shape="rows">Working out the values…</Loading>}
          {loaded?.kind === "needs-key" && <KeyForm wrongKey={loaded.wrongKey} onKey={useKey} />}
          {loaded?.kind === "closed" && (
            <p class="ots-card" role="alert">
              {loaded.message}
            </p>
          )}
          {loaded?.kind === "problem" && (
            <Problem
              page
              what="the trade chart"
              message={loaded.message}
              onRetry={() => setAttempt((n) => n + 1)}
            />
          )}
          {loaded?.kind === "ok" && (
            <Chart {...props} chart={loaded.value} setup={setup} token={token} />
          )}
        </div>
        <SiteFooter from="trade-chart" />
      </PlayerOpener>
    </div>
  );
}
