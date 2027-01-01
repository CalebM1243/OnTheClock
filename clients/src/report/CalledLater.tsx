/** The card's code, asked for when a finished draft's report is on screen. If it doesn't
 * arrive the report stands without the card. */
import type { ComponentProps, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

type Card = typeof import("./Called").Called;

export function CalledLater(props: ComponentProps<Card>): JSX.Element | null {
  const [card, setCard] = useState<{ readonly Card: Card } | null>(null);
  useEffect(() => {
    let live = true;
    import("./Called").then(
      (loaded) => {
        if (live) setCard({ Card: loaded.Called });
      },
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, []);
  return card === null ? null : <card.Card {...props} />;
}
