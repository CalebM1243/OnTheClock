/** The person's prep-board tags as badges next to players in the panel. */
import { createContext, type JSX } from "preact";
import { useContext } from "preact/hooks";

import { TAG_WORDS, type PlayerTag } from "../core/tags";

export const TagsContext = createContext<ReadonlyMap<string, PlayerTag>>(new Map());

/** The tag on a player, with the note as its title; nothing for an untagged player. */
export function TagBadge(props: { readonly playerId: string }): JSX.Element | null {
  const tag = useContext(TagsContext).get(props.playerId);
  if (tag === undefined || (tag.tag === null && tag.note === "")) return null;
  const words = tag.tag === null ? "Note" : TAG_WORDS[tag.tag];
  return (
    <span class="otc-tag" data-tag={tag.tag ?? "note"} title={tag.note || undefined}>
      {words}
      {tag.note === "" ? null : <span class="otc-sr">: {tag.note}</span>}
    </span>
  );
}
