/** The newest question's answer, shared by the trade check and the trade values page. */
import { useRef, useState } from "preact/hooks";

import type { TradeCheckIn, TradeCheckOut } from "../core/api.gen";
import { checkTrade } from "./load";
import type { Finder } from "./Picker";

export type Result =
  | { readonly state: "idle" }
  | { readonly state: "working" }
  | { readonly state: "ok"; readonly answer: TradeCheckOut }
  | { readonly state: "problem"; readonly message: string };

/** `run` asks about `body`; a change to anything in the question hides the answer, and a
 * late answer to an older one is never shown. */
export function useAnswer(
  finder: Finder,
  body: TradeCheckIn,
): { readonly result: Result; readonly run: () => void } {
  const question = JSON.stringify(body);
  const [asked, setAsked] = useState<{ readonly question: string; readonly result: Result }>();
  const latest = useRef(0);
  const run = (): void => {
    const mine = ++latest.current;
    const show = (result: Result): void => setAsked({ question, result });
    show({ state: "working" });
    void checkTrade(finder.fetch, finder.serverUrl, finder.token, body).then((loaded) => {
      if (mine !== latest.current) return;
      if (loaded.kind === "ok") {
        finder.onKeyProblem(null);
        show({ state: "ok", answer: loaded.value });
      } else if (loaded.kind === "needs-key") {
        finder.onKeyProblem(loaded);
        show({ state: "idle" });
      } else {
        show({ state: "problem", message: loaded.message });
      }
    });
  };
  const result: Result = asked?.question === question ? asked.result : { state: "idle" };
  return { result, run };
}
