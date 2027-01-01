/** The person's prep-board tags as badges next to players in the panel, and the star that
 * puts a player on "My list" during a draft. */
import { createContext, type JSX } from "preact";
import { useContext, useState } from "preact/hooks";

import { STAR_TAG, listTag, noteId } from "../core/my-list";
import { TAG_WORDS, tagOf, type PlayerTag } from "../core/tags";

export const TagsContext = createContext<ReadonlyMap<string, PlayerTag>>(new Map());

/** Puts a player on the list or takes him off; true once it is saved. */
export type OnStar = (playerId: string, on: boolean) => Promise<boolean>;

/** Null where nothing can be saved (the panel in a draft room, still pictures): no stars. */
export const StarContext = createContext<OnStar | null>(null);

/** The words a tag is said in: the website gives its own (core/web-tags.ts). */
export const TagWordsContext = createContext(TAG_WORDS);

/** The tag on a player, with the note as its title; nothing for an untagged player.
 * `starSays`: beside a star, which already says "on my list", a plain Target with no note
 * is left unsaid. */
export function TagBadge(props: {
  readonly playerId: string;
  readonly starSays?: boolean;
}): JSX.Element | null {
  const tag = tagOf(useContext(TagsContext), props.playerId);
  const starred = useContext(StarContext) !== null && props.starSays === true;
  const said = useContext(TagWordsContext);
  if (tag === undefined || (tag.tag === null && tag.note === "")) return null;
  if (starred && tag.tag === STAR_TAG && tag.note === "") return null;
  const words = tag.tag === null ? "Note" : said[tag.tag];
  return (
    <span class="otc-tag" data-tag={tag.tag ?? "note"} title={tag.note || undefined}>
      {words}
      {tag.note === "" ? null : <span class="otc-sr">: {tag.note}</span>}
    </span>
  );
}

export function StarShape(): JSX.Element {
  return (
    <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" focusable="false">
      <path
        d="M10 2.4l2.3 4.8 5.2.7-3.8 3.6.9 5.2L10 14.2l-4.6 2.5.9-5.2L2.5 7.9l5.2-.7z"
        stroke="currentColor"
        stroke-width="1.6"
        stroke-linejoin="round"
      />
    </svg>
  );
}

/** The star at the end of a player's row. Pressed, the row is on the list at once; if the
 * save fails it goes back, and the button says so until it is pressed again. Nothing where
 * nothing can be saved, or for a player the notes can't hold. */
export function Star(props: {
  readonly playerId: string;
  readonly name: string;
}): JSX.Element | null {
  const onStar = useContext(StarContext);
  const tags = useContext(TagsContext);
  const [failed, setFailed] = useState(false);
  if (onStar === null || noteId(props.playerId) === null) return null;
  const on = listTag(tags, props.playerId) !== null;
  const press = (): void => {
    setFailed(false);
    void onStar(props.playerId, !on).then((saved) => setFailed(!saved));
  };
  return (
    <button
      type="button"
      class="otc-star"
      aria-pressed={on ? "true" : "false"}
      aria-label={`${props.name} on my list`}
      data-failed={failed ? "true" : undefined}
      title={failed ? "Not saved. Tap to try again." : on ? "On my list" : "Add to my list"}
      onClick={press}
    >
      <StarShape />
      {failed ? (
        <span class="otc-sr" role="status">
          Not saved. Try again.
        </span>
      ) : null}
    </button>
  );
}
