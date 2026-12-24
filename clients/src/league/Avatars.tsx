/** Player pictures (decorative: the player's name is always written beside them)
 * with a lettered fallback (a picture can fail to load or be absent). */
import type { JSX } from "preact";

import { PlayerPic, type PicSource } from "../ui/PlayerPic";

const MAX_SHOWN = 3;

/** Which player a picture address is for: the id and the site the address belongs to. */
function playerOf(photo: string): { id: string; source: PicSource } | null {
  const sleeper = /^https:\/\/sleepercdn\.com\/content\/nfl\/players\/thumb\/(\d{1,12})\.jpg$/.exec(
    photo,
  );
  if (sleeper?.[1] !== undefined) return { id: sleeper[1], source: "sleeper" };
  const espn =
    /^https:\/\/a\.espncdn\.com\/i\/headshots\/nfl\/players\/full\/(\d{1,12})\.png$/.exec(photo);
  if (espn?.[1] !== undefined) return { id: espn[1], source: "espn" };
  return null;
}

export function Avatar(props: { readonly name: string; readonly photo: string }): JSX.Element {
  const { name, photo } = props;
  const who = playerOf(photo);
  // ESPN's full picture is about 235 kB; the shared picture asks for its 8 kB size.
  return (
    <span class="otl-avatar">
      <PlayerPic
        player={{ playerId: who?.id ?? "", name, position: null, team: null }}
        source={who?.source ?? "sleeper"}
      />
    </span>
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
