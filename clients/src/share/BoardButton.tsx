/** "Share the board", on each page a finished board is on (issue #2072). */
import type { JSX } from "preact";

import type { BoardData } from "./board-data";
import { ShareButton } from "./OpenShare";

export function BoardButton({ board }: { readonly board: BoardData }): JSX.Element | null {
  if (board.picks.length === 0) return null;
  return (
    <ShareButton
      load={() => import("./ShareBoard").then((m) => m.ShareBoard)}
      sheet={{ board }}
      label="Share the board"
    />
  );
}
