/** The share sheet of the tier chart's picture (issue #2115). */
import type { JSX } from "preact";
import { useMemo } from "preact/hooks";

import { ShareSheet } from "./ShareSheet";
import { tierCard, type TierData } from "./tier-card";

export function TierSheet(props: TierData & { readonly onClose: () => void }): JSX.Element {
  const { chart, position, season, onClose } = props;
  const card = useMemo(() => tierCard({ chart, position, season }), [chart, position, season]);
  return <ShareSheet card={card} onClose={onClose} />;
}
