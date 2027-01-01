/** "Since you last looked", fetched after the page is drawn. */
import type { ComponentProps, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { part } from "../site/later";
import type { SinceCard, SinceLooked } from "./SinceLooked";

const code = part(
  "since",
  () => import("./SinceLooked"),
  (module) => module.SINCE_CSS,
  <></>,
);

export function SinceLookedLater(props: ComponentProps<typeof SinceLooked>): JSX.Element {
  const it = code.useIt("what changed");
  return it.here === null ? it.wait : <it.here.SinceLooked {...props} />;
}

export function SinceCardLater(props: ComponentProps<typeof SinceCard>): JSX.Element {
  const it = code.useIt("what changed");
  return it.here === null ? it.wait : <it.here.SinceCard {...props} />;
}

/** Fetches the card: "here" when it can be drawn at once, "lost" when it doesn't come. */
export function useCard(): "coming" | "here" | "lost" {
  const [card, setCard] = useState<"coming" | "here" | "lost">(
    code.ifLoaded() === null ? "coming" : "here",
  );
  useEffect(() => {
    if (card !== "coming") return;
    void code.load().then(
      () => setCard("here"),
      () => setCard("lost"),
    );
  }, []);
  return card;
}
