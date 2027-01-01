/** The star in a player's view: pressed while he is followed. */
import type { JSX } from "preact";

import { Icon } from "../site/Icon";
import type { LoadedPlayer } from "./load";
import { type FollowPlace, useFollow } from "./use-follow";

export function FollowStar(props: {
  readonly place: FollowPlace & { readonly player: { readonly playerId: string } };
  readonly loaded: LoadedPlayer;
  readonly onSaved: (why: string | null) => void;
}): JSX.Element | null {
  const follow = useFollow(props.place, props.loaded, props.place.player.playerId, props.onSaved);
  if (follow === null) return null;
  const words = follow.on ? "Following" : "Follow";
  return (
    <button
      type="button"
      class="otv-close otv-follow"
      aria-label={words}
      title={words}
      aria-pressed={follow.on}
      onClick={follow.toggle}
    >
      <Icon name="star" />
    </button>
  );
}
