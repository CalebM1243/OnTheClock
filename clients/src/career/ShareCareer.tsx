/** The sheet for the career card. League names are left off unless ticked. */
import type { JSX } from "preact";
import { useMemo, useState } from "preact/hooks";

import type { CareerLeague, CareerTotals } from "../core/api.gen";
import { careerCard, careerData } from "../share/career-card";
import { ShareSheet } from "../share/ShareSheet";

export function CareerSheet(props: {
  readonly totals: CareerTotals;
  readonly leagues: readonly CareerLeague[];
  readonly onClose: () => void;
}): JSX.Element {
  const [names, setNames] = useState(false);
  const card = useMemo(
    () => careerCard(careerData(props.totals, props.leagues, names)),
    [props.totals, props.leagues, names],
  );
  return (
    <ShareSheet card={card} onClose={props.onClose}>
      <label>
        Show league names
        <input
          type="checkbox"
          checked={names}
          onChange={(e) => setNames(e.currentTarget.checked)}
        />
      </label>
    </ShareSheet>
  );
}
