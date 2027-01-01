/** The share sheet of the steals and busts picture (issue #2183). */
import type { JSX } from "preact";
import { useMemo } from "preact/hooks";

import { seasonValuesCard, type ValuesData } from "./season-values-card";
import { ShareSheet } from "./ShareSheet";

export function SeasonValuesSheet(
  props: ValuesData & { readonly onClose: () => void },
): JSX.Element {
  const { values, shown, players, onClose } = props;
  const card = useMemo(
    () => seasonValuesCard({ values, shown, players }),
    [values, shown, players],
  );
  return <ShareSheet card={card} onClose={onClose} />;
}
