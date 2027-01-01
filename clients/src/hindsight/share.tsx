/** The share sheet for the picture, fetched at the first press. */
import type { JSX } from "preact";

import type { HindsightOut } from "../core/api.gen";
import { hindsightCard } from "../share/hindsight-card";
import { ShareSheet } from "../share/ShareSheet";

export function HindsightSheet(props: {
  readonly best: HindsightOut;
  readonly onClose: () => void;
}): JSX.Element {
  return <ShareSheet card={hindsightCard(props.best)} onClose={props.onClose} />;
}
