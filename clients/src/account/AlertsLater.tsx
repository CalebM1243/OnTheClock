/** The "Phone alerts" card, fetched after the account page has drawn. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AlertSettingsProps } from "./AlertSettings";

type Props = Omit<AlertSettingsProps, "browser">;

type Card = typeof import("./AlertSettings").AccountAlerts;

export function AlertsLater(props: Props): JSX.Element {
  const [card, setCard] = useState<{ readonly Card: Card } | "failed" | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    void import("./AlertSettings").then(
      (m) => live && setCard({ Card: m.AccountAlerts }),
      () => live && setCard("failed"),
    );
    return () => {
      live = false;
    };
  }, [attempt]);
  if (card !== null && card !== "failed") return <card.Card {...props} />;
  return (
    <section class="ots-card" id="alerts" aria-labelledby="ota-alerts">
      <h2 id="ota-alerts">Phone alerts</h2>
      {card === null ? (
        <p class="ots-status">Loading…</p>
      ) : (
        <button type="button" class="ot-btn" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      )}
    </section>
  );
}
