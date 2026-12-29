/** "Copy for the chat" on a league page's first card (issue #2315): at its foot on a phone,
 * at its top right on a laptop (#2748). */
import type { ComponentChildren, JSX } from "preact";

import { type ChatHead } from "./chat-text";
import { chosenLeague, type Platform } from "./choice";
import { CopyText } from "./CopyText";

/** The league's name where this browser knows it, for the text's first line. */
export function chatLeague(
  store: { getItem(key: string): string | null } | undefined,
  platform: Platform,
  leagueId: string,
): string | null {
  if (store === undefined) return null;
  const choice = chosenLeague(store, platform);
  return choice?.leagueId === leagueId ? (choice.name ?? null) : null;
}

/** `tab` is the page's own tab, so the address opens it with nothing of the person's in it. */
export function ChatCopy(props: {
  readonly tab: "standings" | "power" | "odds" | "luck";
  readonly league: string | null;
  readonly text: (head: ChatHead) => string;
  /** What stands beside it: the card's Share. */
  readonly beside?: ComponentChildren;
}): JSX.Element {
  const address = `${location.origin}/app/league/#${props.tab}`;
  return (
    <div class="otl-tools">
      {props.beside}
      <div class="otl-foot">
        <CopyText
          label="Copy for the chat"
          name="Text for the chat"
          text={props.text({ league: props.league, address })}
        />
      </div>
    </div>
  );
}
