/** The star in a player's view before the draft: the same mark as the Board's star (My
 * list). Its script comes only when a view opens. */
import type { JSX } from "preact";
import { useCallback, useEffect, useState } from "preact/hooks";

import { listTag } from "../core/my-list";
import { saveTag } from "../core/save-tag";
import { fetchTags, tagsById, type PlayerTag, type TagsFetch } from "../core/tags";
import { Star, StarContext, TagsContext } from "../ui/tags";
import { useStars } from "../ui/useStars";

const CSS = `
.otl-mine { display: flex; align-items: center; gap: var(--ot-space-2); color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otl-mine .otc-star { display: grid; place-items: center; width: 44px; height: 44px; padding: 0; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: transparent; color: var(--ot-muted); cursor: pointer; }
.otl-mine .otc-star[aria-pressed="true"] { color: var(--ot-accent-text); }
.otl-mine .otc-star[data-failed="true"] { color: var(--ot-bad); }
.otl-mine .otc-star svg { fill: none; stroke: currentColor; stroke-width: 1.6; }
.otl-mine .otc-star[aria-pressed="true"] svg { fill: currentColor; }
.otl-mine .otc-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
`;

export interface AroundStarProps {
  readonly fetch: TagsFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly playerId: string;
  readonly name: string;
  /** A press that was saved: whether he is on My list now. */
  readonly onMarked: (playerId: string, on: boolean) => void;
}

type Tags = ReadonlyMap<string, PlayerTag>;

const NONE: Tags = new Map();

export function AroundStar(props: AroundStarProps): JSX.Element | null {
  const { fetch, serverUrl, token } = props;
  // `null`: not read. A star without the read would save over his note.
  const [read, setRead] = useState<Tags | "failed" | null>(null);
  useEffect(() => {
    let live = true;
    void fetchTags(fetch, serverUrl, token).then((found) => {
      if (live) setRead(found === null ? "failed" : tagsById(found));
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token]);
  const save = useCallback(
    (tag: PlayerTag) => saveTag(fetch, serverUrl, token, tag),
    [fetch, serverUrl, token],
  );
  const stars = useStars(read === null || read === "failed" ? NONE : read, save);
  if (read === null) return null;
  if (read === "failed") return <p class="otv-note">Your list couldn't be read just now.</p>;
  const { onStar } = stars;
  const star = async (playerId: string, on: boolean): Promise<boolean> => {
    const saved = (await onStar?.(playerId, on)) === true;
    if (saved) props.onMarked(playerId, on);
    return saved;
  };
  const on = listTag(stars.tags, props.playerId) !== null;
  return (
    <>
      <style>{CSS}</style>
      <TagsContext.Provider value={stars.tags}>
        <StarContext.Provider value={star}>
          <div class="otl-mine">
            <Star playerId={props.playerId} name={props.name} />
            <span>{on ? "On my list" : "Add to my list"}</span>
          </div>
        </StarContext.Provider>
      </TagsContext.Provider>
    </>
  );
}
