/** The sheet for the Monday mock's picture. The league's name is left out until asked for. */
import type { JSX } from "preact";
import { useMemo, useState } from "preact/hooks";

import type { MondayDraftOut } from "../core/api.gen";
import { dayOf } from "../monday/model";
import { mondayCard } from "./monday-card";
import { ShareSheet } from "./ShareSheet";

export function MondaySheet(props: {
  readonly draft: MondayDraftOut;
  readonly league: string;
  readonly onClose: () => void;
}): JSX.Element {
  const { draft, league } = props;
  const [named, setNamed] = useState(false);
  const card = useMemo(
    () => mondayCard(draft, named ? league : "", dayOf(draft.week)),
    [draft, league, named],
  );
  return (
    <ShareSheet card={card} onClose={props.onClose}>
      <label>
        Show the league's name
        <input
          type="checkbox"
          checked={named}
          onChange={(e) => setNamed(e.currentTarget.checked)}
        />
      </label>
    </ShareSheet>
  );
}
