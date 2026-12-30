/**
 * The dynasty trade page's frame: picks the league format, loads the value chart,
 * asks for the access key when the server wants one, then shows the trade checker
 * and the chart. The key is the dashboard's own (same origin, same stored settings).
 */
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { Problem } from "../site/Problem";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { TradeFormat } from "../core/api.gen";
import { type Carried, carriedSides } from "../core/trade-carry";
import { useMine } from "./mine";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { type OwnFormat, useOwnFormat } from "./league-format";
import { type DynastyFetch, type LoadedValues, loadValues } from "./load";
import { Movers } from "./Movers";
import { TradeBuilder } from "./TradeBuilder";
import { PickTable, ValueList } from "./ValueTables";
import { useView, Views, type View } from "./views";
import { PageHeader } from "../site/PageHeader";
import { Loading } from "../league/Loading";
import { KeyForm } from "../site/KeyForm";
import { PlayerOpener } from "../player/Tap";
import { SiteFooter } from "../ui/SiteNav";

export interface DynastyAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: DynastyFetch;
  /** The season a new pick defaults to (next year's rookie draft). */
  readonly thisYear: number;
}

const FORMATS: readonly { readonly format: TradeFormat; readonly label: string }[] = [
  { format: "1qb", label: "1 QB" },
  { format: "sf", label: "Superflex" },
];

export function DynastyApp(props: DynastyAppProps): JSX.Element {
  const { serverUrl, storage, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  // The league's own format until the person picks one here; `null` while the league is read.
  const own = useOwnFormat(storage, fetch, serverUrl, token);
  const [picked, setPicked] = useState<TradeFormat | null>(null);
  const format = picked ?? own?.format ?? null;
  const [loaded, setLoaded] = useState<LoadedValues | null>(null);
  const [attempt, setAttempt] = useState(0);
  // A trade brought from "Check a trade" (#3200) opens on its check.
  const [carried] = useState(() => carriedSides(globalThis.location?.search ?? ""));
  const [view, setView] = useView(carried === null ? "values" : "trade");
  // A change of format starts the trade over; say so if one was in progress.
  const [inTrade, setInTrade] = useState(false);
  const [cleared, setCleared] = useState(false);
  const pickFormat = (next: TradeFormat): void => {
    if (next === format) return;
    setCleared(inTrade);
    setInTrade(false);
    setPicked(next);
  };

  useEffect(() => {
    if (format === null) return;
    let live = true;
    // Values already shown stay until the new ones arrive, so the pressed choice stays put.
    setLoaded((shown) => (shown?.kind === "ok" ? shown : null));
    void loadValues(fetch, serverUrl, token, format).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, format, attempt]);

  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setAttempt((n) => n + 1);
  };

  const mine = useMine(loaded?.kind === "ok", storage, fetch, serverUrl, token);
  const signedOut = useSignedOut(token, loaded?.kind === "needs-key");
  if (signedOut) {
    const wrong = loaded?.kind === "needs-key" && loaded.wrongKey;
    return <SignInPage page="dynasty" wrongKey={wrong} onKey={useKey} current="/app/dynasty/" />;
  }
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PageHeader
          page="dynasty"
          heading="Dynasty values"
          line={line(loaded, picked === null ? own : null)}
        />
        <Views
          view={view}
          onPick={(next) => {
            setCleared(false);
            setView(next);
          }}
        />
        {cleared && (
          <p class="ots-meaning" role="status">
            Your trade was cleared: the values differ between 1 QB and Superflex.
          </p>
        )}
        <Body
          loaded={loaded}
          view={view}
          format={format}
          token={token}
          props={props}
          onKey={useKey}
          onRetry={() => setAttempt((n) => n + 1)}
          onFormat={pickFormat}
          onInTrade={setInTrade}
          mine={mine}
          // Picking a format by hand starts over: what the address brought is gone too.
          carried={picked === null ? carried : null}
        />
        <SiteFooter current="/app/dynasty/" />
      </PlayerOpener>
    </div>
  );
}

/** The one line under the title; the number of seasons is the server's. It names the league
 * when the page opened on its superflex values. */
function line(loaded: LoadedValues | null, own: OwnFormat | null): string | undefined {
  if (loaded?.kind !== "ok") return undefined;
  const whose = own?.league ? ` Superflex values, for ${own.league}.` : "";
  return `Points above a starter, next ${loaded.values.horizon} seasons.${whose}`;
}

function FormatChoice(props: {
  readonly format: TradeFormat | null;
  readonly onFormat: (format: TradeFormat) => void;
}): JSX.Element {
  return (
    <div class="ot-chips" role="group" aria-label="League format">
      {FORMATS.map((f) => (
        <button
          key={f.format}
          type="button"
          aria-pressed={props.format === f.format}
          onClick={() => props.onFormat(f.format)}
        >
          {f.label}
        </button>
      ))}
    </div>
  );
}

function Body(p: {
  readonly view: View;
  readonly onFormat: (format: TradeFormat) => void;
  readonly onInTrade: (inTrade: boolean) => void;
  readonly loaded: LoadedValues | null;
  readonly format: TradeFormat | null;
  readonly token: string;
  readonly props: DynastyAppProps;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
  readonly mine: ReadonlySet<string>;
  readonly carried: Carried | null;
}): JSX.Element {
  const { loaded } = p;
  if (loaded === null) return <Loading shape="rows">Loading the values…</Loading>;
  if (loaded.kind === "needs-key") return <KeyForm wrongKey={loaded.wrongKey} onKey={p.onKey} />;
  if (loaded.kind === "problem")
    return <Problem page what="dynasty values" message={loaded.message} onRetry={p.onRetry} />;
  const choice = <FormatChoice format={p.format} onFormat={p.onFormat} />;
  return (
    <div class="ots-page">
      <div class="otdy-values" hidden={p.view !== "values"}>
        <ValueList values={loaded.values} choice={choice} mine={p.mine} />
      </div>
      <div hidden={p.view !== "movers"}>
        {p.view === "movers" && (
          <>
            <div class="otdy-format">{choice}</div>
            <Movers
              values={loaded.values}
              server={{ serverUrl: p.props.serverUrl, token: p.token, fetch: p.props.fetch }}
            />
          </>
        )}
      </div>
      <div hidden={p.view !== "trade"}>
        {p.view === "trade" && <div class="otdy-format">{choice}</div>}
        <TradeBuilder
          key={loaded.values.format}
          values={loaded.values}
          serverUrl={p.props.serverUrl}
          token={p.token}
          fetch={p.props.fetch}
          thisYear={p.props.thisYear}
          onInTrade={p.onInTrade}
          carried={p.carried}
        />
      </div>
      <div hidden={p.view !== "picks"}>
        {p.view === "picks" && <div class="otdy-format">{choice}</div>}
        <PickTable values={loaded.values} />
      </div>
      <About horizon={loaded.values.horizon} season={loaded.values.season} />
    </div>
  );
}

function About(props: { readonly horizon: number; readonly season: string }): JSX.Element {
  return (
    <details class="ots-fold">
      <summary>What a value means</summary>
      <p class="ots-meaning">
        A value is the fantasy points (full PPR) a player is expected to score above the best player
        left once every team has its starters, over the next {props.horizon} seasons, added up, in a
        12-team league. Players are ordered by Sleeper's current dynasty draft list (read with the{" "}
        {props.season} projections); how much each place is worth was measured on about 40,000 real
        dynasty startups and 50,000 rookie drafts from 2021 to 2024, by what the players really
        scored.
      </p>
      <p class="ots-meaning">
        So the order is the market's, and the spacing is measured. It doesn't know injuries or news
        the list hasn't caught yet, and seasons after those {props.horizon} count nothing.
      </p>
    </details>
  );
}
