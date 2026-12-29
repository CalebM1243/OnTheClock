/** A league's plan: read once, and saved whole after each change, one save at a time. */
import { useEffect, useRef, useState } from "preact/hooks";

import type { PlanRound } from "../../core/api.gen";
import { loadPlan, savePlan, type PlanServer } from "./load";

export interface Plan {
  /** `null` until it is read: nothing may be changed, or a save would replace it unseen. */
  readonly rounds: readonly PlanRound[] | null;
  /** The spot the saved plan was made for. */
  readonly madeFor: number | null;
  /** What to tell the person: a failed read or save, or a save that went over another. */
  readonly said: string;
  /** Resolves once the server has it (or has refused). */
  readonly change: (rounds: PlanRound[], spot: number) => Promise<void>;
}

/** Said on the window when the plan was changed from outside the page that shows it. */
export const PLAN_CHANGED = "ot:plan-changed";

export const REPLACED =
  "This plan had been changed somewhere else since you opened it. Yours is saved over it.";

interface Held {
  rounds: PlanRound[];
  spot: number | null;
}

export function usePlan(server: PlanServer, league: string): Plan {
  const [rounds, setRounds] = useState<PlanRound[] | null>(null);
  const [madeFor, setMadeFor] = useState<number | null>(null);
  // Two, so reading the plan again never wipes what a save had to say.
  const [unread, setUnread] = useState("");
  const [saved, setSaved] = useState("");
  const base = useRef<string | null>(null);
  const waiting = useRef<Held | null>(null);
  const busy = useRef(false);
  const { serverUrl, token } = server;
  // Kept aside: a page may hand a new function each draw, and the plan is read once.
  const fetch = useRef(server.fetch);

  const [reads, setReads] = useState(0);
  const shown = useRef("");
  useEffect(() => {
    const again = (): void => setReads((n) => n + 1);
    window.addEventListener(PLAN_CHANGED, again);
    return () => window.removeEventListener(PLAN_CHANGED, again);
  }, []);

  useEffect(() => {
    let open = true;
    // Another league's plan never stands in while this one loads.
    const asked = JSON.stringify([serverUrl, token, league]);
    if (shown.current !== asked) {
      shown.current = asked;
      setRounds(null);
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
      setMadeFor(got.value.spot ?? null);
      setRounds([...(got.value.rounds ?? [])]);
    });
    return () => void (open = false);
  }, [serverUrl, token, league, reads]);

  const send = async (): Promise<void> => {
    busy.current = true;
    while (waiting.current !== null) {
      const next = waiting.current;
      waiting.current = null;
      const got = await savePlan({ fetch: fetch.current, serverUrl, token }, league, {
        ...next,
        base: base.current,
      });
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
  };

  const sending = useRef<Promise<void>>(Promise.resolve());
  const change = (next: PlanRound[], spot: number): Promise<void> => {
    const made = spot === 0 ? madeFor : spot;
    setRounds(next);
    setMadeFor(made);
    waiting.current = { rounds: next, spot: made };
    if (!busy.current) sending.current = send();
    return sending.current;
  };
  return { rounds, madeFor, said: saved || unread, change };
}
