/**
 * The dynasty trade page's frame: picks the league format, loads the value chart,
 * asks for the access key when the server wants one, then shows the trade checker
 * and the chart. The key is the dashboard's own (same origin, same stored settings).
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { TradeFormat } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { type DynastyFetch, type LoadedValues, loadValues } from "./load";
import { TradeBuilder } from "./TradeBuilder";
import { ValueTables } from "./ValueTables";
import { PageHeader } from "../site/PageHeader";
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
  const [format, setFormat] = useState<TradeFormat>("1qb");
  const [loaded, setLoaded] = useState<LoadedValues | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    setLoaded(null);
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

  return (
    <div class="ots-frame">
      <PageHeader page={"dynasty"} title="dynasty" />
      <div class="otdy-formats" role="group" aria-label="League format">
        {FORMATS.map((f) => (
          <button
            key={f.format}
            type="button"
            aria-pressed={format === f.format}
            onClick={() => setFormat(f.format)}
          >
            {f.label}
          </button>
        ))}
      </div>
      <Body
        loaded={loaded}
        format={format}
        token={token}
        props={props}
        onKey={useKey}
        onRetry={() => setAttempt((n) => n + 1)}
      />
      <SiteFooter />
    </div>
  );
}

function Body(p: {
  readonly loaded: LoadedValues | null;
  readonly format: TradeFormat;
  readonly token: string;
  readonly props: DynastyAppProps;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded } = p;
  if (loaded === null) return <p class="ots-status">Loading the values…</p>;
  if (loaded.kind === "needs-key") return <KeyForm wrongKey={loaded.wrongKey} onKey={p.onKey} />;
  if (loaded.kind === "problem")
    return (
      <div class="ots-status">
        <p class="otd-problem" role="alert">
          {loaded.message}
        </p>
        <button type="button" onClick={p.onRetry}>
          Try again
        </button>
      </div>
    );
  return (
    <div class="ots-page">
      <About horizon={loaded.values.horizon} season={loaded.values.season} />
      <TradeBuilder
        key={p.format}
        values={loaded.values}
        serverUrl={p.props.serverUrl}
        token={p.token}
        fetch={p.props.fetch}
        thisYear={p.props.thisYear}
      />
      <ValueTables values={loaded.values} />
    </div>
  );
}

function About(props: { readonly horizon: number; readonly season: string }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otdy-about">
      <header class="ots-head">
        <h2 id="otdy-about" class="ots-head-kicker">
          What a value means
        </h2>
        <p class="ots-headline">
          Points above a starter, added up over the next {props.horizon} seasons.
        </p>
      </header>
      <details class="ots-fold">
        <summary>How this is figured</summary>
        <p class="ots-meaning">
          A value is the fantasy points (full PPR) a player is expected to score above a starter's
          replacement level over the next {props.horizon} seasons, added up, in a 12-team league.
          Players are ordered by Sleeper's current dynasty draft list (read with the {props.season}{" "}
          projections); how much each place is worth was measured on about 40,000 real dynasty
          startups and 50,000 rookie drafts from 2021 to 2024, by what the players really scored.
        </p>
        <p class="ots-meaning">
          So the order is the market's, and the spacing is measured. It doesn't know injuries or
          news the list hasn't caught yet, and seasons after those {props.horizon} count nothing.
        </p>
      </details>
    </section>
  );
}

function KeyForm(props: {
  readonly wrongKey: boolean;
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const [value, setValue] = useState("");
  return (
    <form
      class="otd-setup"
      onSubmit={(event) => {
        event.preventDefault();
        const key = value.trim();
        if (key !== "") props.onKey(key);
      }}
    >
      <p>Dynasty trade values are open to invited users. Enter your access key.</p>
      <label>
        Access key
        <input
          type="password"
          autocomplete="off"
          maxLength={512}
          value={value}
          onInput={(event) => setValue((event.target as HTMLInputElement).value)}
        />
      </label>
      {props.wrongKey && (
        <p class="otd-problem" role="alert">
          That key didn't work. Check you copied all of it (it starts with otc_), or ask the person
          who invited you for a new one.
        </p>
      )}
      <button type="submit">Show the values</button>
    </form>
  );
}
