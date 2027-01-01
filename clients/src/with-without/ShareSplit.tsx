/** The share sheet of a split, fetched at the first press. */
import type { JSX } from "preact";
import { useMemo } from "preact/hooks";

import { ShareSheet } from "../share/ShareSheet";
import { splitCard, type SplitData } from "./card";

export function SplitSheet(props: {
  readonly data: SplitData;
  readonly onClose: () => void;
}): JSX.Element {
  const card = useMemo(() => splitCard(props.data), [props.data]);
  return <ShareSheet card={card} onClose={props.onClose} />;
}
