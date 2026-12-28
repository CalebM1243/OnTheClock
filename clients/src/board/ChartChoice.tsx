/** "List" or "Chart" for one position (issue #2115): the choice, remembered on this device,
 * and the chart's own script, fetched the first time it is wanted. */
import type { FunctionComponent, JSX } from "preact";
import { createContext } from "preact";
import { useContext, useEffect, useState } from "preact/hooks";

import type { TierChartProps } from "./TierChart";

const KIND_KEY = "ontheclock.board.kind.v1";

export type Kind = "list" | "chart";

interface Store {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

/** Where the choice is remembered. */
export const KindStore = createContext<Store | null>(null);

function saved(store: Store | null): Kind {
  try {
    return store?.getItem(KIND_KEY) === "chart" ? "chart" : "list";
  } catch {
    return "list";
  }
}

export function useKind(): readonly [Kind, (kind: Kind) => void] {
  const store = useContext(KindStore);
  const [kind, setKind] = useState<Kind>(() => saved(store));
  const choose = (next: Kind): void => {
    setKind(next);
    try {
      store?.setItem(KIND_KEY, next);
    } catch {
      // Blocked or full storage: the choice lasts until the page is left.
    }
  };
  return [kind, choose];
}

export function KindChoice(props: {
  readonly kind: Kind;
  readonly onKind: (kind: Kind) => void;
}): JSX.Element {
  return (
    <div class="ot-chips otb-kind" role="group" aria-label="Show tiers as">
      {(["list", "chart"] as const).map((kind) => (
        <button
          key={kind}
          type="button"
          class="otb-chip"
          aria-pressed={props.kind === kind}
          onClick={() => props.onKind(kind)}
        >
          {kind === "list" ? "List" : "Chart"}
        </button>
      ))}
    </div>
  );
}

type Loaded = FunctionComponent<TierChartProps>;

export function LazyTierChart(props: TierChartProps): JSX.Element {
  const [code, setCode] = useState<{ readonly Chart: Loaded } | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    if (failed) return undefined;
    import("./TierChart").then(
      (m) => live && setCode({ Chart: m.TierChart }),
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, [failed]);
  if (code !== null) return <code.Chart {...props} />;
  if (failed) {
    return (
      <p class="otb-empty" role="alert">
        The chart didn't load.{" "}
        <button type="button" class="otb-link" onClick={() => setFailed(false)}>
          Try again
        </button>
      </p>
    );
  }
  return (
    <p class="otb-empty" role="status">
      Drawing the chart…
    </p>
  );
}
