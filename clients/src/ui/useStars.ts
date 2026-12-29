/** The person's tags while a draft is open, with the stars pressed in it: a star shows at
 * once, is saved in the background, and goes back if the save fails. */
import { useCallback, useEffect, useRef, useState } from "preact/hooks";

import { noteId, starred, withTag } from "../core/my-list";
import { tagOf, type PlayerTag } from "../core/tags";
import type { OnStar } from "./tags";

/** Saves one tag; true once the server has it. */
export type SaveTag = (tag: PlayerTag) => Promise<boolean>;

type Tags = ReadonlyMap<string, PlayerTag>;

const NONE: Tags = new Map();

/** `loaded` as read from the server, with this draft's stars over it; `onStar` is null
 * where there is no way to save, and until the tags have been read (`loaded` undefined):
 * a star pressed before that doesn't know what is kept on the player. */
export function useStars(
  loaded: Tags | undefined,
  save: SaveTag | undefined,
): { readonly tags: Tags; readonly onStar: OnStar | null } {
  const [tags, setTags] = useState(loaded ?? NONE);
  const now = useRef(tags);
  now.current = tags;
  // The tags can be read again: what was pressed here stays on top of them.
  const pressed = useRef(new Map<string, PlayerTag>());
  useEffect(() => {
    let next = loaded ?? NONE;
    for (const tag of pressed.current.values()) next = withTag(next, tag);
    setTags(next);
  }, [loaded]);
  const onStar = useCallback<OnStar>(
    async (playerId, on) => {
      const id = noteId(playerId);
      if (save === undefined || id === null) return false;
      const was = tagOf(now.current, id) ?? { playerId: id, tag: null, note: "" };
      const next = starred(now.current, id, on);
      const show = (tag: PlayerTag): void => {
        pressed.current.set(id, tag);
        setTags((old) => withTag(old, tag));
      };
      show(next);
      const saved = await save(next).catch(() => false);
      // Pressed again meanwhile: the later press decides what shows.
      if (!saved && pressed.current.get(id) === next) show({ ...was, playerId: id });
      return saved;
    },
    [save],
  );
  return { tags, onStar: save === undefined || loaded === undefined ? null : onStar };
}
