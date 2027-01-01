/** The share sheet of the best team, fetched at the first press. */
import type { JSX } from "preact";
import { useMemo } from "preact/hooks";

import { lineupCard, type LineupData } from "../share/lineup-card";
import { ShareSheet } from "../share/ShareSheet";

export function LeadersSheet(props: {
  readonly data: LineupData;
  readonly onClose: () => void;
}): JSX.Element {
  const card = useMemo(() => lineupCard(props.data), [props.data]);
  return <ShareSheet card={card} onClose={props.onClose} />;
}
