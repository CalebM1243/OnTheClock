/** A league's plan: read once, and saved whole after each change, one save at a time. */
import { useEffect, useRef, useState } from "preact/hooks";

import type { PlanIn, PlanOut, PlanRound } from "../../core/api.gen";
import { loadPlan, savePlan, type PlanServer } from "./load";

export interface Plan {
  /** `null` until it is read: nothing may be changed, or a save would replace it unseen. */
  readonly rounds: readonly PlanRound[] | null;
  /** The spot the saved plan was made for. */
  readonly madeFor: number | null;
  /** The roster spots of an auction's plan; `null` when it has none, or isn't read. */
  readonly money: MoneyPlan | null;
  /** What to tell the person: a failed read or save, or a save that went over another. */
  readonly said: string;
  /** Resolves once the server has it (or has refused). */
  readonly change: (rounds: PlanRound[], spot: number) => Promise<void>;
  /** The same for an auction's spots; `true` when the server has them. */
  readonly changeMoney: (money: MoneyPlan) => Promise<boolean>;
}

/** An auction's plan as it is saved: dollars and players for each roster spot. */
export type MoneyPlan = Required<Pick<PlanIn, "spots">> & Pick<PlanIn, "money">;

/** Said on the window when the plan was changed from outside the page that shows it. */
export const PLAN_CHANGED = "ot:plan-changed";

export const REPLACED =
  "This plan had been changed somewhere else since you opened it. Yours is saved over it.";

/** A plan whole: the rounds of a snake and the spots of an auction are saved together, so a
 * change to one never drops the other. */
export type Held = Omit<PlanIn, "base">;

const NONE: Held = { rounds: [], spot: null };

export const heldOf = ({ rounds, spot, spots, money }: PlanOut): Held => ({
  rounds: rounds ?? [],
  spot: spot ?? null,
  ...(spots === undefined ? {} : { spots }),
  ...(money === undefined ? {} : { money }),
});

/** Counts the changes made from outside this page: after each the plan is read again. */
function useChanges(): number {
  const [reads, setReads] = useState(0);
  useEffect(() => {
    const again = (): void => setReads((n) => n + 1);
    window.addEventListener(PLAN_CHANGED, again);
    return () => window.removeEventListener(PLAN_CHANGED, again);
  }, []);
  return reads;
}

export function usePlan(server: PlanServer, league: string): Plan {
  const [held, setHeld] = useState<Held | null>(null);
  // Two, so reading the plan again never wipes what a save had to say.
  const [unread, setUnread] = useState("");
  const [saved, setSaved] = useState("");
  const base = useRef<string | null>(null);
  const waiting = useRef<Held | null>(null);
  // The newest whole plan, for two changes made before the page is drawn again.
  const newest = useRef<Held>(NONE);
  const busy = useRef(false);
  const { serverUrl, token } = server;
  // Kept aside: a page may hand a new function each draw, and the plan is read once.
  const fetch = useRef(server.fetch);

  const reads = useChanges();
  const shown = useRef("");

  useEffect(() => {
    let open = true;
    // Another league's plan never stands in while this one loads.
    const asked = JSON.stringify([serverUrl, token, league]);
    if (shown.current !== asked) {
      shown.current = asked;
      setHeld(null);
      setSaved("");
    }
    setUnread("");
    void loadPlan({ fetch: fetch.current, serverUrl, token }, league).then((got) => {
      if (!open) return;
      if (got.kind !== "ok") {
        setUnread(got.kind === "problem" ? got.message : "Sign in again to see your plan.");
        return;
      }
      base.current = got.value.updatedAt ?? null;
      newest.current = heldOf(got.value);
      setHeld(newest.current);
    });
    return () => void (open = false);
  }, [serverUrl, token, league, reads]);

  const send = async (): Promise<boolean> => {
    busy.current = true;
    let kept = false;
    while (waiting.current !== null) {
      const next = waiting.current;
      waiting.current = null;
      const got = await savePlan({ fetch: fetch.current, serverUrl, token }, league, {
        ...next,
        base: base.current,
      });
      kept = got.kind === "ok";
      if (got.kind !== "ok") {
        setSaved(
          got.kind === "problem" ? `Not saved. ${got.message}` : "Not saved. Sign in again.",
        );
        continue;
      }
      base.current = got.value.updatedAt ?? null;
      setSaved(got.value.replaced ? REPLACED : "");
    }
    busy.current = false;
    return kept;
  };

  const sending = useRef<Promise<boolean>>(Promise.resolve(true));
  const put = (part: Partial<Held>): Promise<boolean> => {
    newest.current = { ...newest.current, ...part };
    setHeld(newest.current);
    waiting.current = newest.current;
    if (!busy.current) sending.current = send();
    return sending.current;
  };
  const spots = held?.spots;
  return {
    rounds: held?.rounds ?? null,
    madeFor: held?.spot ?? null,
    money:
      spots === undefined
        ? null
        : { spots, ...(held?.money === undefined ? {} : { money: held.money }) },
    said: saved || unread,
    change: async (rounds, spot) => {
      await put(spot === 0 ? { rounds } : { rounds, spot });
    },
    changeMoney: (money) => put(money),
  };
}
