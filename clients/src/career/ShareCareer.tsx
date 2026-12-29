/** The sheet for the career card. League names are left off unless ticked. */
import type { JSX } from "preact";
import { useMemo, useState } from "preact/hooks";

import type { CareerLeague, CareerTotals, EspnCareerLeague } from "../core/api.gen";
import { careerCard, careerData } from "../share/career-card";
import { espnTitles } from "./espn";
import { ShareSheet } from "../share/ShareSheet";

export function CareerSheet(props: {
  readonly totals: CareerTotals | null;
  readonly leagues: readonly CareerLeague[];
  readonly espn: readonly EspnCareerLeague[];
  readonly onClose: () => void;
}): JSX.Element {
  const [names, setNames] = useState(false);
  const card = useMemo(
    () => careerCard(careerData(props.totals, props.leagues, names, props.espn)),
    [props.totals, props.leagues, props.espn, names],
  );
  return (
    <ShareSheet card={card} onClose={props.onClose}>
      {(props.totals !== null || espnTitles(props.espn).length > 0) && (
        <label>
          Show league names
          <input
            type="checkbox"
            checked={names}
            onChange={(e) => setNames(e.currentTarget.checked)}
          />
        </label>
      )}
    </ShareSheet>
  );
}
