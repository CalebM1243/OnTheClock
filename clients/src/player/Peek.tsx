/**
 * The small card under a resting mouse (#2227): what the row knows at once, the rest when the
 * server answers. For the eye only: keys and screen readers use the full view, so it is
 * hidden from them and takes no focus. Loaded with `import()` by Tap.tsx.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { clock, weekday } from "../core/clock";
import { injuryView } from "../core/injury";
import { Pic } from "../ui/pics";
import type { LoadedPlayer, PlayerPlace } from "./load";
import { factsOf, peekAt, type PeekFacts } from "./peek-read";
import { PEEK_CSS } from "./peek.styles";
import type { TapPlayer } from "./Tap";

export interface PeekProps {
  readonly player: TapPlayer;
  /** The name or picture the mouse rests on, and where across it. */
  readonly from: HTMLElement;
  readonly x: number;
  /** Nothing to ask with on the prep pages: the row's own facts are all there is. */
  readonly place: PlayerPlace | null;
  /** The mouse came onto the card, or left it. */
  readonly onHold: () => void;
  readonly onLeave: () => void;
  readonly onClose: () => void;
  readonly onOpen: () => void;
}

const when = (at: string): string => {
  const time = new Date(at);
  return Number.isNaN(time.getTime()) ? "" : `${weekday(time)} ${clock(time)}`;
};

/** Below the name, or above it where there is more room; never past an edge. */
function spot(from: HTMLElement, x: number): Record<string, string> {
  const at = from.getBoundingClientRect();
  const { innerWidth: width, innerHeight: height } = window;
  const left = Math.max(8, Math.min(x - 40, width - Math.min(280, width - 16) - 8));
  const below = height - at.bottom;
  return below < 240 && at.top > below
    ? { left: `${left}px`, bottom: `${height - at.top + 2}px` }
    : { left: `${left}px`, top: `${at.bottom + 2}px` };
}

/** Closed by Escape, by the page scrolling under it and by any click. */
function useGone(onClose: () => void): void {
  useEffect(() => {
    const key = (e: KeyboardEvent): void => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", key);
    window.addEventListener("scroll", onClose, { capture: true, passive: true });
    return () => {
      document.removeEventListener("keydown", key);
      window.removeEventListener("scroll", onClose, { capture: true });
    };
  }, [onClose]);
}

function Games({ last }: { readonly last: PeekFacts["last"] }): JSX.Element | null {
  if (last.length === 0) return null;
  const top = Math.max(1, ...last.map((g) => g.points));
  return (
    <div class="ot-peek-games">
      {last.map((g) => (
        <span key={g.week}>
          <small>{g.points.toFixed(1)}</small>
          <i style={{ height: `${Math.max(2, (Math.max(0, g.points) / top) * 30)}px` }} />
          <small>Wk {g.week}</small>
        </span>
      ))}
    </div>
  );
}

function Answered({ loaded }: { readonly loaded: LoadedPlayer | null }): JSX.Element | null {
  if (loaded?.kind !== "ok") return null;
  const facts = factsOf(loaded.view, when);
  return (
    <>
      {facts.game !== null && <p>{facts.game}</p>}
      {facts.expected !== null && <p>{facts.expected.toFixed(1)} expected</p>}
      <Games last={facts.last} />
    </>
  );
}

export function Peek(props: PeekProps): JSX.Element {
  const { player, place } = props;
  const [loaded, setLoaded] = useState<LoadedPlayer | null>(null);
  useGone(props.onClose);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    if (place === null || player.facts !== undefined) return undefined;
    void peekAt(place, player.playerId, () => live).then((answer) => {
      if (live) setLoaded(answer);
    });
    return () => {
      live = false;
    };
  }, [player.playerId]);
  const hurt = player.injury ? (injuryView(player.injury)?.tag ?? player.injury) : null;
  return (
    // For the mouse alone: the name itself is the button for everyone else.
    <div
      class="ot-peek"
      aria-hidden="true"
      style={spot(props.from, props.x)}
      onPointerEnter={props.onHold}
      onPointerLeave={props.onLeave}
      onClick={props.onOpen}
    >
      <style>{PEEK_CSS}</style>
      <div class="ot-peek-head">
        <Pic player={player} />
        <div>
          <strong>{player.name}</strong>
          <span>{[player.position, player.team, hurt].filter(Boolean).join(" · ")}</span>
        </div>
      </div>
      <Answered loaded={loaded} />
      {player.facts?.tiles.map((tile) => (
        <p key={tile.name}>
          {tile.name}: {tile.value}
        </p>
      ))}
      <p class="ot-peek-more">Click for more</p>
    </div>
  );
}
