/** The picks card's sheet, on its own so that no other page carries its drawing. */
import type { JSX } from "preact";
import { useMemo } from "preact/hooks";

import type { PicksOut } from "../core/api.gen";
import { picksCard, picksData } from "./picks-card";
import { ShareSheet } from "./ShareSheet";

export function PicksSheet(props: {
  readonly picks: PicksOut;
  readonly onClose: () => void;
}): JSX.Element | null {
  const card = useMemo(() => {
    const data = picksData(props.picks);
    return data === null ? null : picksCard(data);
  }, [props.picks]);
  return card === null ? null : <ShareSheet card={card} onClose={props.onClose} />;
}
