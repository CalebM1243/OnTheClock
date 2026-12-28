/** Under a spot nobody on the bench fits, while the week's games are on: one line naming a
 * free player who still plays, and the way to the list he is on (still-free.ts). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { FreePlayersAnswer } from "../core/api.gen";
import type { Asking } from "./find-player";
import { keptFree, loadFreeKept } from "./free-load";
import { askFree, slotPosition, stillFreeLine } from "./still-free";

function useFreeAt(asking: Asking, slot: string): FreePlayersAnswer | null {
  const position = slotPosition(slot);
  const [read, setRead] = useState(() =>
    position === undefined ? null : keptFree(asking, position),
  );
  const { serverUrl, token, platform, leagueId, username } = asking;
  useEffect(() => {
    if (position === undefined) return undefined;
    let live = true;
    void loadFreeKept(asking, position).then((found) => {
      if (live) setRead(found);
    });
    return () => {
      live = false;
    };
  }, [position, serverUrl, token, platform, leagueId, username]);
  return read?.kind === "ok" ? read.answer : null;
}

export function StillFree(props: {
  readonly asking: Asking;
  readonly slot: string;
  /** Opens the Waivers tab; without it the line stands alone. */
  readonly onOpen?: (() => void) | undefined;
}): JSX.Element | null {
  const answer = useFreeAt(props.asking, props.slot);
  const line = answer === null ? null : stillFreeLine(answer, props.slot);
  if (line === null) return null;
  const { onOpen } = props;
  return (
    <div class="otl-stillfree">
      <p class="otl-note">{line.text}</p>
      {onOpen !== undefined && (
        <button
          type="button"
          class="ot-btn"
          data-wrap="true"
          onClick={() => {
            askFree(slotPosition(props.slot) ?? null);
            onOpen();
          }}
        >
          {line.link}
        </button>
      )}
    </div>
  );
}
