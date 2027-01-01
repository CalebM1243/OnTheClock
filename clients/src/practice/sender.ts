/** How the practice page sends a change of the draft, and what it says when one fails. */
import { useEffect, useRef, useState } from "preact/hooks";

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
  const sending = useRef(false);
  const send: Sender["send"] = (call, recover) => {
    // One at a time: a tap as the pick clock runs out is one pick, never two.
    if (sending.current) return;
    sending.current = true;
    setBusy(true);
    setProblem(null);
    void call().then(async (answer) => {
      if (answer.ok) {
        sending.current = false;
        setBusy(false);
        onChange(answer.value);
        return;
      }
      const fresh = recover === undefined ? null : await recover(answer);
      sending.current = false;
      setBusy(false);
      if (fresh !== null) onChange(fresh);
      setProblem(answer.message);
      onRefused?.(answer.status);
    });
  };
  return { busy, problem, setProblem, send };
}
