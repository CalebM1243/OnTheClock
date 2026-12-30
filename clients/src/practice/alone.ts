/** Drafting with the advice hidden: the panel goes on as before, the page only covers it, and
 * each own pick is kept beside the panel's first choice for that turn. */
import { useEffect, useRef, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import type { PracticeState } from "./load";
import { freshLast, lastAlone, loadLast, pickedAt, saveLast, type Choice } from "./past-list";

/** The panel's first choice, and how many picks were on the board when it was that. */
export interface Top {
  readonly picksMade: number;
  readonly playerId: string;
  readonly name: string;
}

/** `kept` with the draft's newest own pick, when the panel had a first choice for that very
 * turn; picks taken back since are dropped. */
export function withChoice(
  kept: readonly Choice[],
  draft: PracticeState,
  top: Top | null,
): readonly Choice[] {
  const still = kept.filter((c) => draft.mine.some((pick) => pick.pickNo === c.pickNo));
  const pick = draft.mine.at(-1);
  if (pick === undefined || top?.picksMade !== pick.pickNo - 1) return still;
  if (still.some((c) => c.pickNo === pick.pickNo)) return still;
  const same = pick.playerId === top.playerId;
  const at = pickedAt(pick, draft.teams);
  return [...still, { pickNo: pick.pickNo, at, you: pick.name, top: top.name, same }];
}

export interface Alone {
  /** The advice is covered now. */
  readonly on: boolean;
  /** This draft can be drafted without it (a snake draft that isn't over). */
  readonly can: boolean;
  readonly set: (on: boolean) => void;
}

export function useAlone(
  storage: TextStore,
  draft: PracticeState,
  top: Top | null,
  /** The draft is being finished for the person: those are not their picks. */
  finishing: boolean,
  /** Set when the next pick is not the person's own: their time ran out. */
  given?: { current: boolean },
): Alone {
  const [wanted, setWanted] = useState(() => lastAlone(storage));
  const can = draft.auction === null && !draft.byHand && !draft.complete;
  // The answer to a pick clears the panel's choice: what it was is remembered here.
  const last = useRef<Top | null>(null);
  if (top !== null) last.current = top;
  const { draftId } = draft;
  const count = draft.mine.length;
  const seen = useRef({ draftId, count });
  useEffect(() => {
    const before = seen.current;
    seen.current = { draftId, count };
    if (before.draftId !== draftId || before.count === count) return;
    const kept = loadLast(storage, draftId) ?? freshLast(draftId);
    const own = !finishing && given?.current !== true;
    if (given !== undefined) given.current = false;
    const picked = wanted && own && count > before.count && draft.auction === null;
    const choices = withChoice(kept.choices, draft, picked ? last.current : null);
    if (choices.length !== kept.choices.length || picked) saveLast(storage, { ...kept, choices });
  }, [draftId, count]);
  const set = (on: boolean): void => {
    setWanted(on);
    saveLast(storage, { ...(loadLast(storage, draftId) ?? freshLast(draftId)), alone: on });
  };
  return { on: wanted && can, can, set };
}
