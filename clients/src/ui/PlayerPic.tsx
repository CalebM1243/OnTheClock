/**
 * One player, looked at the same way on every page: his picture on his team's color with
 * the team's logo on its edge, and beside it his name and "position · team".
 *
 * The picture is decoration: the name and team are always written beside it, so it is
 * hidden from screen readers. His letters are drawn by the style sheet from `data-letters`, so they never get into copied or searched text. Its box has a fixed size, so nothing moves when a picture
 * arrives late, never arrives, or is blocked. Pictures load only near the screen.
 */
import { createContext, type ComponentChildren, type JSX } from "preact";
import { useContext, useState } from "preact/hooks";

import { bareId } from "../core/player-id";
import { teamColor } from "./team-colors";

/** Which site the ids are from; "none" asks nobody for anything and shows only letters. */
export type PicSource = "sleeper" | "espn" | "yahoo" | "none";
/** s 28 px (dense tables), m 40 px (lists), l 64 px (the few players that lead a page). */
export type PicSize = "s" | "m" | "l";

export interface PicPlayer {
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
}

/** Addresses given from outside, in place of the site's own: the extension's panel in
 * ESPN's room (`extension/espn-pictures.ts`). "" for a picture there isn't one of. */
export interface PictureAddresses {
  readonly head: (player: PicPlayer, size: PicSize) => string;
  readonly logo: (team: string | null) => string;
}

export const PictureAddressesContext = createContext<PictureAddresses | null>(null);

/** True in the extension's build, which leaves the image addresses out altogether. */
declare const __OTC_NO_PICTURES__: boolean | undefined;

const ESPN = "https://a.espncdn.com";

/** His picture's address; "" when he can't have one (a defense, an id we don't know). */
export function headUrl(playerId: string, source: PicSource, size: PicSize = "m"): string {
  if (typeof __OTC_NO_PICTURES__ !== "undefined") return "";
  if (source === "none") return "";
  const [prefix, bare] = playerId.includes(":") ? playerId.split(":", 2) : [source, playerId];
  if (bare === undefined || !/^\d{1,12}$/.test(bare)) return "";
  if (prefix === "sleeper") return `https://sleepercdn.com/content/nfl/players/thumb/${bare}.jpg`;
  if (prefix !== "espn") return "";
  // The full picture is about 235 kB; the image server cuts it to about 8 (23 for "l").
  const [w, h] = size === "l" ? [176, 128] : [96, 70];
  return `${ESPN}/combiner/i?img=/i/headshots/nfl/players/full/${bare}.png&w=${w}&h=${h}`;
}

/** ESPN's logo server has its own name for Washington. */
export const logoCode = (team: string): string => (team === "WAS" ? "wsh" : team.toLowerCase());

/** The team's logo, about 3 kB; "" without a team. */
export function logoUrl(team: string | null): string {
  if (typeof __OTC_NO_PICTURES__ !== "undefined") return "";
  if (team === null || !/^[A-Z]{2,3}$/.test(team)) return "";
  return `${ESPN}/combiner/i?img=/i/teamlogos/nfl/500/${logoCode(team)}.png&w=64&h=64`;
}

export function letters(name: string): string {
  const parts = name
    .replace(/[^\p{L}\s]/gu, "")
    .split(/\s+/)
    .filter((part) => part !== "" && !/^(jr|sr|ii|iii|iv|v)$/i.test(part));
  const last = parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? "") : "";
  return ((parts[0]?.[0] ?? "?") + last).toUpperCase();
}

function Picture(props: {
  readonly src: string;
  readonly class: string;
  readonly onFail: () => void;
}): JSX.Element {
  return (
    <img
      class={props.class}
      alt=""
      loading="lazy"
      decoding="async"
      referrerPolicy="no-referrer"
      onError={props.onFail}
      src={props.src}
    />
  );
}

/** His face; a defense has none (its logo is the picture). */
function headOf(player: PicPlayer, source: PicSource, size: PicSize): string {
  return player.position === "DEF" ? "" : headUrl(player.playerId, source, size);
}

/** The round part: a defense's whole logo, his face, or his letters. */
function Disc(props: {
  readonly player: PicPlayer;
  /** "" when there is no logo to show. */
  readonly logo: string;
  /** "" when there is no face to show. */
  readonly head: string;
  readonly onFail: (src: string) => () => void;
}): JSX.Element {
  const { player, logo, head, onFail } = props;
  const defense = player.position === "DEF";
  const whole = defense && logo !== "";
  let inside: JSX.Element;
  if (whole) inside = <Picture key={logo} class="op-big-logo" src={logo} onFail={onFail(logo)} />;
  else if (head !== "")
    inside = <Picture key={head} class="op-head" src={head} onFail={onFail(head)} />;
  else
    inside = (
      <span
        class="op-letters"
        data-letters={defense ? (player.team ?? "D") : letters(player.name)}
      />
    );
  // His club's color stands only behind a real picture: letters on it look like a team.
  const kind = whole ? " op-disc-logo" : head === "" ? " op-disc-letters" : "";
  return <span class={`op-disc${kind}`}>{inside}</span>;
}

export function PlayerPic(props: {
  readonly player: PicPlayer;
  /** Required: a wrong site would show another man's face for the same number. */
  readonly source: PicSource;
  readonly size?: PicSize;
}): JSX.Element {
  const { player, source, size = "m" } = props;
  // The addresses that failed, so a row reused for another player tries his picture.
  const [failed, setFailed] = useState<readonly string[]>([]);
  const fail = (src: string) => () => setFailed((was) => [...was, src]);
  // A defense's id is its club ("DET"): some lists of picks leave its club out.
  const club = player.team ?? (player.position === "DEF" ? bareId(player.playerId) : null);
  const color = teamColor(club);
  const given = useContext(PictureAddressesContext);
  const defense = player.position === "DEF";
  const logo = given ? given.logo(club) : source === "none" ? "" : logoUrl(club);
  const showLogo = logo !== "" && !failed.includes(logo);
  const head = given ? (defense ? "" : given.head(player, size)) : headOf(player, source, size);
  const showHead = head !== "" && !failed.includes(head);
  return (
    <span
      class={`op-pic op-${size}`}
      style={{ "--team": color.fill, "--team-ink": color.ink }}
      aria-hidden="true"
    >
      <Disc player={player} logo={showLogo ? logo : ""} head={showHead ? head : ""} onFail={fail} />
      {!defense && size !== "s" && showLogo && (
        <span class="op-logo">
          <Picture key={logo} class="op-logo-img" src={logo} onFail={fail(logo)} />
        </span>
      )}
    </span>
  );
}

/** Picture, name, and "position · team" under it; `children` follow the name. */
export function PlayerCell(props: {
  readonly player: PicPlayer;
  readonly source: PicSource;
  readonly size?: PicSize;
  /** More words for the second line ("40.1 pts"). */
  readonly more?: ComponentChildren;
  readonly children?: ComponentChildren;
  /** A picture that does something (a button around it), in place of the plain one. */
  readonly pic?: ComponentChildren;
  readonly class?: string;
}): JSX.Element {
  const { player } = props;
  return (
    <span class={props.class === undefined ? "op-cell" : `op-cell ${props.class}`}>
      {props.pic ?? <PlayerPic player={player} source={props.source} size={props.size ?? "m"} />}
      <span class="op-words">
        <span class="op-name">
          {player.name}
          {props.children}
        </span>
        <span class="op-meta">
          {player.position !== null && (
            <span class="op-pos" data-pos={player.position}>
              {player.position}
            </span>
          )}
          {player.team !== null && <span>{player.team}</span>}
          {props.more}
        </span>
      </span>
    </span>
  );
}
