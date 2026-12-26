/** How the practice page sends a change of the draft, and what it says when one fails. */
import { useEffect, useState } from "preact/hooks";

import type { Answer, Client, PracticeState } from "./load";

export interface Sender {
  readonly busy: boolean;
  readonly problem: string | null;
  readonly setProblem: (problem: string | null) => void;
  /** Sends the call; a successful answer's draft goes to the page. When it fails,
   * `recover` may answer with the draft as it now stands (shown with the problem). */
  readonly send: (
    call: () => Promise<Answer<PracticeState>>,
    recover?: (failed: Failure) => Promise<PracticeState | null> | PracticeState | null,
  ) => void;
}

export type Failure = { readonly status: number; readonly message: string };

export function useSender(
  api: Client,
  onChange: (draft: PracticeState) => void,
  onRefused?: (status: number) => void,
): Sender {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // A message from before a new key no longer holds.
  useEffect(() => setProblem(null), [api]);
  const send: Sender["send"] = (call, recover) => {
    setBusy(true);
    setProblem(null);
    void call().then(async (answer) => {
      if (answer.ok) {
        setBusy(false);
        onChange(answer.value);
        return;
      }
      const fresh = recover === undefined ? null : await recover(answer);
      setBusy(false);
      if (fresh !== null) onChange(fresh);
      setProblem(answer.message);
      onRefused?.(answer.status);
    });
  };
  return { busy, problem, setProblem, send };
}
