/** "Send this card": the picture, with the other team's name left out on request. */
import type { JSX } from "preact";
import { useMemo, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { LEAVE_OUT_KEY } from "../share/leave-out";
import { ShareSheet } from "../share/ShareSheet";
import { storyCard, storyData } from "../share/season-story-card";
import type { StoryCard } from "./cards";

export function StorySheet(props: {
  readonly card: StoryCard;
  readonly team: string;
  readonly season: number | undefined;
  readonly storage: TextStore;
  readonly onClose: () => void;
}): JSX.Element {
  const { card, team, season, storage } = props;
  const [hide, setHide] = useState(() => storage.getItem(LEAVE_OUT_KEY) === "1");
  const named = card.lines.some((line) => line.against !== undefined);
  const picture = useMemo(
    () => storyCard(storyData(card, team, season, hide)),
    [card.id, team, season, hide],
  );
  const change = (next: boolean): void => {
    setHide(next);
    storage.setItem(LEAVE_OUT_KEY, next ? "1" : "0");
  };
  return (
    <ShareSheet card={picture} onClose={props.onClose}>
      {named && (
        <label>
          Leave out the other team's name
          <input type="checkbox" checked={hide} onChange={(e) => change(e.currentTarget.checked)} />
        </label>
      )}
    </ShareSheet>
  );
}
