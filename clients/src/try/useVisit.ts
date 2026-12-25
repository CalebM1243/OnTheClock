/** Where a visit is, kept in the address and nowhere else: each pick is a step in the
 * browser's history, so reload and Back work. */
import { useEffect, useRef, useState } from "preact/hooks";

import {
  FIRST_URL,
  TURNS,
  answerUrl,
  compareUrl,
  ask,
  placeFrom,
  placeQuery,
  type Board,
  type Ending,
  type First,
  type Place,
  type Seen,
  type TryFetch,
} from "./data";

export type View =
  | { readonly kind: "loading" | "resting" }
  | { readonly kind: "failed"; readonly place: Place | null }
  | { readonly kind: "board"; readonly board: Board; readonly pack: string; readonly path: string }
  | { readonly kind: "between"; readonly picks: readonly Seen[]; readonly then: View }
  | {
      readonly kind: "result";
      readonly ending: Ending;
      readonly ours: Ending;
      readonly place: Place;
    };

type Facts = Pick<First, "numbersFrom" | "standsIn">;

export interface Visit {
  readonly view: View;
  readonly facts: Facts | null;
  /** Said once when the address named a draft the server no longer has. */
  readonly expired: boolean;
  /** True once the person has moved, so the new screen's heading takes the focus. */
  readonly moved: boolean;
  /** Take a choice on the board shown. */
  readonly pick: (choice: number) => void;
  readonly again: () => void;
  readonly retry: () => void;
  /** The other teams' picks have been shown. */
  readonly arrive: () => void;
}

/** The screen at `place`: a board, or the result after the last pick. */
async function screenAt(fetchFn: TryFetch, place: Place): Promise<View | "gone"> {
  if (place.path.length < TURNS) {
    const got = await ask<Board>(fetchFn, answerUrl(place));
    if ("error" in got) return got.error === "gone" ? "gone" : { kind: "failed", place };
    return { kind: "board", board: got.ok, ...place };
  }
  const ourPlace = { pack: place.pack, path: "0".repeat(TURNS) };
  const theirs = ask<Ending>(fetchFn, answerUrl(place));
  const ours = place.path === ourPlace.path ? theirs : ask<Ending>(fetchFn, compareUrl(ourPlace));
  const [a, b] = await Promise.all([theirs, ours]);
  if ("error" in a) return a.error === "gone" ? "gone" : { kind: "failed", place };
  if ("error" in b) return b.error === "gone" ? "gone" : { kind: "failed", place };
  return { kind: "result", ending: a.ok, ours: b.ok, place };
}

export function useVisit(fetchFn: TryFetch, reducedMotion: boolean): Visit {
  const [view, setView] = useState<View>({ kind: "loading" });
  const [facts, setFacts] = useState<Facts | null>(null);
  const [expired, setExpired] = useState(false);
  const [moved, setMoved] = useState(false);
  // Only the newest step may change the screen: Back can overtake a slow answer.
  const step = useRef(0);

  const show = async (place: Place | null, animate = false): Promise<void> => {
    const mine = ++step.current;
    setView(
      animate ? { kind: "between", picks: [], then: { kind: "loading" } } : { kind: "loading" },
    );
    let next: View | "gone" = place === null ? "gone" : await screenAt(fetchFn, place);
    if (next === "gone") {
      const got = await ask<First>(fetchFn, FIRST_URL);
      if (mine !== step.current) return;
      if ("error" in got) {
        setView(got.error === "gone" ? { kind: "resting" } : { kind: "failed", place });
        return;
      }
      const { pack, board, numbersFrom, standsIn } = got.ok;
      setFacts({ numbersFrom, standsIn });
      setExpired(place !== null);
      if (place !== null) history.replaceState(null, "", location.pathname);
      next = { kind: "board", board, pack, path: "" };
    }
    if (mine !== step.current) return;
    const picks =
      next.kind === "board" ? next.board.since : next.kind === "result" ? next.ending.since : [];
    setView(
      animate && !reducedMotion && picks.length > 0 ? { kind: "between", picks, then: next } : next,
    );
  };

  /** The facts for the foot, for a visit that opened in the middle. */
  const learn = async (): Promise<void> => {
    const got = await ask<First>(fetchFn, FIRST_URL);
    if ("ok" in got) setFacts({ numbersFrom: got.ok.numbersFrom, standsIn: got.ok.standsIn });
  };

  useEffect(() => {
    const opened = placeFrom(location.search);
    void show(opened);
    if (opened !== null) void learn();
    const back = (): void => {
      setMoved(true);
      void show(placeFrom(location.search));
    };
    addEventListener("popstate", back);
    return () => removeEventListener("popstate", back);
  }, []);

  return {
    view,
    facts,
    expired,
    moved,
    pick: (choice) => {
      if (view.kind !== "board") return;
      const place = { pack: view.pack, path: `${view.path}${choice}` };
      history.pushState(null, "", placeQuery(place));
      setMoved(true);
      setExpired(false);
      scrollTo(0, 0);
      void show(place, true);
    },
    again: () => {
      history.pushState(null, "", location.pathname);
      setMoved(true);
      scrollTo(0, 0);
      void show(null);
    },
    retry: () => {
      if (view.kind === "failed") void show(view.place);
    },
    arrive: () =>
      setView((now) => (now.kind === "between" && now.picks.length > 0 ? now.then : now)),
  };
}
