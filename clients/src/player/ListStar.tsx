/** The star in a player's view that puts him on "My list" (#3155): the League view's follow
 * star, for the person's draft list. Nothing where nothing can be saved. */
import type { JSX } from "preact";
import { useContext, useState } from "preact/hooks";

import { listTag, noteId } from "../core/my-list";
import { Icon } from "../site/Icon";
import { StarContext, TagsContext } from "../ui/tags";

export function ListStar({ playerId }: { readonly playerId: string }): JSX.Element | null {
  const onStar = useContext(StarContext);
  const tags = useContext(TagsContext);
  const [failed, setFailed] = useState(false);
  if (onStar === null || noteId(playerId) === null) return null;
  const on = listTag(tags, playerId) !== null;
  const press = (): void => {
    setFailed(false);
    void onStar(playerId, !on).then((saved) => setFailed(!saved));
  };
  return (
    <>
      <button
        type="button"
        class="otv-close otv-follow"
        aria-label="On my list"
        aria-pressed={on}
        title={failed ? "Not saved. Tap to try again." : on ? "On my list" : "Add to my list"}
        onClick={press}
      >
        <Icon name="star" />
      </button>
      {failed && (
        <span class="ot-sr" role="status">
          Not saved. Try again.
        </span>
      )}
    </>
  );
}
