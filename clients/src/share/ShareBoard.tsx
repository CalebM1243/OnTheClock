/** The sheet for the draft board picture, with the choice to mark your own column. Loaded,
 * with the drawing, at the first press. */
import type { JSX } from "preact";
import { useMemo, useState } from "preact/hooks";

import { boardCard } from "./board-card";
import type { BoardData } from "./board-data";
import { ShareSheet } from "./ShareSheet";

export function ShareBoard(props: {
  readonly board: BoardData;
  readonly onClose: () => void;
}): JSX.Element {
  const { board } = props;
  const [marked, setMarked] = useState(true);
  const card = useMemo(() => boardCard(board, marked), [board, marked]);
  return (
    <ShareSheet card={card} onClose={props.onClose}>
      {board.mine !== null && (
        <label>
          Mark my team
          <input
            type="checkbox"
            checked={marked}
            onChange={(e) => setMarked(e.currentTarget.checked)}
          />
        </label>
      )}
    </ShareSheet>
  );
}
