/** "List" or "Chart" for one position (issue #2115), and "List" or "Side by side" for all of
 * them (issue #2954): each choice remembered on this device, and the other view's own script,
 * fetched the first time it is wanted. */
import type { FunctionComponent, JSX } from "preact";
import { createContext } from "preact";
import { useContext, useEffect, useState } from "preact/hooks";

import type { BoardOut } from "../core/api.gen";
import { useWide } from "../rankings/columns";
import { POSITIONS } from "./model";
import type { SideBySideProps } from "./SideBySide";

import type { TierChartProps } from "./TierChart";

const KIND_KEY = "ontheclock.board.kind.v1";
const SIDE_KEY = "ontheclock.board.side.v1";
/** Below this four columns would be too narrow to read. */
export const SIDE_WIDE = "(min-width: 1100px)";

export type Kind = "list" | "chart";

interface Store {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

/** Where the choice is remembered. */
export const KindStore = createContext<Store | null>(null);

function saved(store: Store | null, key: string, other: string): boolean {
  try {
    return store?.getItem(key) === other;
  } catch {
    return false;
  }
}

/** Whether `other` was chosen over the list, and a way to choose. */
function useRemembered(key: string, other: string): readonly [boolean, (on: boolean) => void] {
  const store = useContext(KindStore);
  const [on, setOn] = useState(() => saved(store, key, other));
  const choose = (next: boolean): void => {
    setOn(next);
    try {
      store?.setItem(key, next ? other : "list");
    } catch {
      // Blocked or full storage: the choice lasts until the page is left.
    }
  };
  return [on, choose];
}

export function useKind(): readonly [Kind, (kind: Kind) => void] {
  const [chart, setChart] = useRemembered(KIND_KEY, "chart");
  return [chart ? "chart" : "list", (kind) => setChart(kind === "chart")];
}

/** Side by side is offered from 1100 px, for every position at once, where the four columns
 * hold everybody (not with defenders). */
export function useSide(
  board: BoardOut,
  here: boolean,
): {
  readonly offered: boolean;
  readonly on: boolean;
  readonly choose: (on: boolean) => void;
} {
  const wide = useWide(SIDE_WIDE);
  const [chosen, choose] = useRemembered(SIDE_KEY, "side");
  const known: readonly string[] = POSITIONS;
  const offered = here && wide && board.players.every((p) => known.includes(p.position ?? ""));
  return { offered, on: offered && chosen, choose };
}

function Choice(props: {
  readonly options: readonly [string, string];
  /** The second one is chosen. */
  readonly on: boolean;
  readonly onChoose: (on: boolean) => void;
}): JSX.Element {
  return (
    <div class="ot-chips otb-kind" role="group" aria-label="Show tiers as">
      {props.options.map((label, at) => (
        <button
          key={label}
          type="button"
          class="otb-chip"
          aria-pressed={props.on === (at === 1)}
          onClick={() => props.onChoose(at === 1)}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

export function KindChoice(props: {
  readonly kind: Kind;
  readonly onKind: (kind: Kind) => void;
}): JSX.Element {
  return (
    <Choice
      options={["List", "Chart"]}
      on={props.kind === "chart"}
      onChoose={(chart) => props.onKind(chart ? "chart" : "list")}
    />
  );
}

export function SideChoice(props: {
  readonly on: boolean;
  readonly onSide: (on: boolean) => void;
}): JSX.Element {
  return <Choice options={["List", "Side by side"]} on={props.on} onChoose={props.onSide} />;
}

/** A view whose script is fetched the first time it is shown. */
function later<P extends object>(
  load: () => Promise<FunctionComponent<P>>,
  waiting: string,
  failedWords: string,
): FunctionComponent<P> {
  return function Later(props: P): JSX.Element {
    const [code, setCode] = useState<{ readonly View: FunctionComponent<P> } | null>(null);
    const [failed, setFailed] = useState(false);
    useEffect(() => {
      let live = true;
      if (failed) return undefined;
      load().then(
        (View) => live && setCode({ View }),
        () => live && setFailed(true),
      );
      return () => {
        live = false;
      };
    }, [failed]);
    if (code !== null) return <code.View {...props} />;
    if (failed) {
      return (
        <p class="otb-empty" role="alert">
          {failedWords}{" "}
          <button type="button" class="otb-link" onClick={() => setFailed(false)}>
            Try again
          </button>
        </p>
      );
    }
    return (
      <p class="otb-empty" role="status">
        {waiting}
      </p>
    );
  };
}

export const LazyTierChart = later<TierChartProps>(
  () => import("./TierChart").then((m) => m.TierChart),
  "Drawing the chart…",
  "The chart didn't load.",
);

export const LazySideBySide = later<SideBySideProps>(
  () => import("./SideBySide").then((m) => m.SideBySide),
  "Lining them up…",
  "The columns didn't load.",
);
