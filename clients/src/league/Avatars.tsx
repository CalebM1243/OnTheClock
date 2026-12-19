/** Player pictures (decorative: the player's name is always written beside them)
 * with a lettered fallback (a picture can fail to load or be absent). */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { initials } from "./insights";

const MAX_SHOWN = 3;

export function Avatar(props: { readonly name: string; readonly photo: string }): JSX.Element {
  const { name, photo } = props;
  const [failed, setFailed] = useState(false);
  if (photo === "" || failed) {
    return (
      <span class="otl-avatar otl-avatar-text" aria-hidden="true">
        {initials(name)}
      </span>
    );
  }
  return (
    <img
      class="otl-avatar"
      src={photo}
      alt=""
      width={44}
      height={44}
      loading="lazy"
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
    />
  );
}

export function Avatars(props: {
  readonly names: readonly string[];
  readonly photos: readonly string[];
}): JSX.Element | null {
  const { names, photos } = props;
  if (names.length === 0) return null;
  const extra = names.length - MAX_SHOWN;
  return (
    <span class="otl-avatars">
      {names.slice(0, MAX_SHOWN).map((name, i) => (
        <Avatar key={`${name}-${i}`} name={name} photo={photos?.[i] ?? ""} />
      ))}
      {extra > 0 && (
        <span class="otl-avatar otl-avatar-text" aria-hidden="true">
          +{extra}
        </span>
      )}
    </span>
  );
}
