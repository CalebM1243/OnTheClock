/** The account's money plan beside what was paid, at the end of a practice auction. */
import type { JSX } from "preact";

import { useMoney } from "../board/plan/use-money";
import type { TextStore } from "../dashboard/remembered";
import type { Client, PracticePick, PracticeSettings } from "./load";
import { againstPlan, planKey, type Against } from "./planned";

export function AgainstPlan(props: {
  readonly api: Client;
  readonly storage: TextStore | undefined;
  readonly settings: PracticeSettings;
  readonly budget: number;
  readonly mine: readonly PracticePick[];
}): JSX.Element | null {
  const { api, storage, settings, budget, mine } = props;
  const server = { fetch: api.fetch, serverUrl: api.baseUrl, token: api.token };
  const { saved } = useMoney(server, planKey(settings), storage);
  const lines = againstPlan(saved, budget, mine);
  return lines === null ? null : <AgainstList lines={lines} />;
}

export function AgainstList({ lines }: { readonly lines: readonly Against[] }): JSX.Element {
  return (
    <ul class="otp-against" aria-label="Against your plan">
      {lines.map((line) => (
        <li key={line.on}>
          Planned <b>${line.planned}</b> on {line.on}, spent <b>${line.spent}</b>
        </li>
      ))}
    </ul>
  );
}
