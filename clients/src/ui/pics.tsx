/** Player pictures for the League tabs. The tab says once which site its ids come from
 * (league ids are bare numbers on both), and every player line asks for his picture. */
import type { ComponentChildren, JSX } from "preact";
import { createContext } from "preact";
import { useContext } from "preact/hooks";

import { PlayerPic, type PicPlayer, type PicSize, type PicSource } from "./PlayerPic";

const Source = createContext<PicSource>("none");

/** Tells every picture inside which site the player ids are from. Without it (the browser
 * extension, a page that never asked) nobody is asked for a picture: letters only. */
export function sourceOf(platform: string): PicSource {
  return platform === "espn" || platform === "sleeper" ? platform : "none";
}

export function PicturesFrom(props: {
  readonly platform: string;
  readonly children: ComponentChildren;
}): JSX.Element {
  return <Source.Provider value={sourceOf(props.platform)}>{props.children}</Source.Provider>;
}

/** His picture, with a little room after it, ready to sit before his name in a line. */
export function Pic(props: { readonly player: PicPlayer; readonly size?: PicSize }): JSX.Element {
  const source = useContext(Source);
  return (
    <span class="op-lead">
      <PlayerPic player={props.player} source={source} size={props.size ?? "m"} />
    </span>
  );
}
