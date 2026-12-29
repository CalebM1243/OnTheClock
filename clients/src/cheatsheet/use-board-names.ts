/** The board's players, read only when the sheet's own rows are missing one it needs. */
import { useEffect, useState } from "preact/hooks";

import type { BoardPlayer } from "../core/api.gen";

export type LoadNames = (season: string) => Promise<readonly BoardPlayer[] | null>;

export function useBoardNames(
  missing: boolean,
  season: string,
  loadNames: LoadNames | undefined,
): readonly BoardPlayer[] {
  const [board, setBoard] = useState<readonly BoardPlayer[]>([]);
  useEffect(() => {
    if (!missing || loadNames === undefined) return undefined;
    let live = true;
    void loadNames(season).then((read) => {
      if (live && read !== null) setBoard(read);
    });
    return () => {
      live = false;
    };
  }, [missing, season]);
  return board;
}
