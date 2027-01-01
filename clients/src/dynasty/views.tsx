/** The four views of the dynasty page (player values first), kept in the address so a
 * link still opens one: `#trade`, `#picks`, `#movers`, or nothing for the values. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

export type View = "values" | "movers" | "trade" | "picks";

export const VIEWS: readonly (readonly [View, string])[] = [
  ["values", "Player values"],
  ["movers", "Movers"],
  ["trade", "Check a trade"],
  ["picks", "Picks"],
];

export function viewOfHash(hash: string): View {
  const found = VIEWS.find(([id]) => hash === `#${id}`);
  return found?.[0] ?? "values";
}

/** `bare`: the view when the address names none. */
export function useView(bare: View = "values"): readonly [View, (view: View) => void] {
  const [view, setView] = useState<View>(() => {
    const hash = globalThis.location?.hash ?? "";
    return hash === "" ? bare : viewOfHash(hash);
  });
  useEffect(() => {
    const read = (): void => setView(viewOfHash(globalThis.location.hash));
    globalThis.addEventListener?.("hashchange", read);
    return () => globalThis.removeEventListener?.("hashchange", read);
  }, []);
  const open = (next: View): void => {
    const { pathname, search } = globalThis.location;
    const hash = next === "values" ? "" : `#${next}`;
    globalThis.history?.replaceState(globalThis.history.state, "", `${pathname}${search}${hash}`);
    setView(next);
  };
  return [view, open];
}

export function Views(props: {
  readonly view: View;
  readonly onPick: (view: View) => void;
}): JSX.Element {
  return (
    <div class="ot-seg" role="group" aria-label="Dynasty views">
      {VIEWS.map(([id, label]) => (
        <button
          key={id}
          type="button"
          aria-pressed={props.view === id}
          onClick={() => props.onPick(id)}
        >
          {label}
        </button>
      ))}
    </div>
  );
}
