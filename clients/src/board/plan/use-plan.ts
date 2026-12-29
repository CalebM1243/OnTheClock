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
  readonly change: (rounds: PlanRound[], spot: number) => void;
}

export const REPLACED =
  "This plan had been changed somewhere else since you opened it. Yours is saved over it.";

interface Held {
  rounds: PlanRound[];
  spot: number | null;
}

export function usePlan(server: PlanServer, league: string): Plan {
  const [rounds, setRounds] = useState<PlanRound[] | null>(null);
  const [madeFor, setMadeFor] = useState<number | null>(null);
  const [said, setSaid] = useState("");
  const base = useRef<string | null>(null);
  const waiting = useRef<Held | null>(null);
  const busy = useRef(false);
  const { fetch, serverUrl, token } = server;

  useEffect(() => {
    let open = true;
    setRounds(null);
    setSaid("");
    void loadPlan({ fetch, serverUrl, token }, league).then((got) => {
      if (!open) return;
      if (got.kind !== "ok") {
        setSaid(got.kind === "problem" ? got.message : "Sign in again to see your plan.");
        return;
      }
      base.current = got.value.updatedAt ?? null;
      setMadeFor(got.value.spot ?? null);
      setRounds([...(got.value.rounds ?? [])]);
    });
    return () => void (open = false);
  }, [fetch, serverUrl, token, league]);

  const send = async (): Promise<void> => {
    if (busy.current) return;
    busy.current = true;
    while (waiting.current !== null) {
      const next = waiting.current;
      waiting.current = null;
      const got = await savePlan({ fetch, serverUrl, token }, league, {
        ...next,
        base: base.current,
      });
      if (got.kind !== "ok") {
        setSaid(got.kind === "problem" ? `Not saved. ${got.message}` : "Not saved. Sign in again.");
        continue;
      }
      base.current = got.value.updatedAt ?? null;
      setSaid(got.value.replaced ? REPLACED : "");
    }
    busy.current = false;
  };

  const change = (next: PlanRound[], spot: number): void => {
    const made = spot === 0 ? madeFor : spot;
    setRounds(next);
    setMadeFor(made);
    waiting.current = { rounds: next, spot: made };
    void send();
  };
  return { rounds, madeFor, said, change };
}
