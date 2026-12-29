import { useEffect, useState } from "preact/hooks";

import { tagsById, type PlayerTag } from "../core/tags";

/** The person's prep-board tags, read once per key while a draft is followed; undefined
 * until a read works, which is not the same as having none. */
export function useTags(
  load: ((token: string) => Promise<readonly PlayerTag[] | null>) | undefined,
  token: string | null,
): ReadonlyMap<string, PlayerTag> | undefined {
  const [tags, setTags] = useState<ReadonlyMap<string, PlayerTag>>();
  useEffect(() => {
    // Another key's tags are not this one's.
    setTags(undefined);
    if (load === undefined || token === null) return undefined;
    let live = true;
    void load(token)
      .then((read) => {
        if (live && read !== null) setTags(tagsById(read));
      })
      .catch(() => undefined); // no tags is not an error: the page works as before
    return () => {
      live = false;
    };
  }, [load, token]);
  return tags;
}
