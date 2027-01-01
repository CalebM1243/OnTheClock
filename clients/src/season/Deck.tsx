/** The cards one at a time: tap, swipe, the buttons or the arrow keys go on and back. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { Icon } from "../site/Icon";
import { ShareButton } from "../share/ShareButton";
import { CardView } from "./CardView";
import type { StoryCard } from "./cards";

/** A finger that travels this far sideways is a swipe, not a tap. */
const SWIPE_PX = 40;

interface Touched {
  readonly x: number;
  readonly y: number;
}

/** The deck's gestures: a swipe either way, or a tap on the card to go on. */
function useGestures(go: (by: number) => void) {
  const from = useRef<Touched | null>(null);
  const swiped = useRef(false);
  return {
    onPointerDown: (e: PointerEvent): void => {
      from.current = { x: e.clientX, y: e.clientY };
      swiped.current = false;
    },
    onPointerUp: (e: PointerEvent): void => {
      const start = from.current;
      from.current = null;
      if (start === null) return;
      const across = e.clientX - start.x;
      if (Math.abs(across) < SWIPE_PX || Math.abs(across) < Math.abs(e.clientY - start.y)) return;
      swiped.current = true;
      go(across < 0 ? 1 : -1);
    },
    onClick: (): void => {
      if (!swiped.current) go(1);
      swiped.current = false;
    },
  };
}

function useArrowKeys(go: (by: number) => void): void {
  useEffect(() => {
    const press = (e: KeyboardEvent): void => {
      const inside = e.target instanceof Element && e.target.closest("dialog, input, select");
      if (e.defaultPrevented || inside) return;
      if (e.key === "ArrowRight") go(1);
      else if (e.key === "ArrowLeft") go(-1);
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  }, [go]);
}

export function Deck(props: {
  readonly cards: readonly StoryCard[];
  readonly team: string;
  readonly season: number | undefined;
  readonly storage: TextStore;
}): JSX.Element {
  const { cards } = props;
  const [at, setAt] = useState(0);
  const seen = useRef(new Set<number>());
  const go = useRef((by: number): void => {
    setAt((now) => Math.min(cards.length - 1, Math.max(0, now + by)));
  }).current;
  useArrowKeys(go);
  const gestures = useGestures(go);
  const index = Math.min(at, cards.length - 1);
  const card = cards[index];
  const was = seen.current.has(index);
  useEffect(() => {
    seen.current.add(index);
  }, [index]);
  if (card === undefined) return <></>;
  return (
    <section class="otss-deck" aria-roledescription="carousel" aria-label="Your season in cards">
      <div class="otss-stage" aria-live="polite" {...gestures}>
        <CardView key={card.id} card={card} seen={was} />
      </div>
      <div class="otss-dots" aria-hidden="true">
        {cards.map((one, i) => (
          <i key={one.id} data-on={i === index ? "" : undefined} />
        ))}
      </div>
      <p class="ot-sr" role="status">
        Card {index + 1} of {cards.length}
      </p>
      <div class="otss-controls">
        <button type="button" class="ot-btn" onClick={() => go(-1)} disabled={index === 0}>
          <Icon name="chevron-left" />
          Back
        </button>
        <ShareButton
          key={card.id}
          label="Send this card"
          load={() => import("./StorySheet").then((m) => m.StorySheet)}
          sheet={{ card, team: props.team, season: props.season, storage: props.storage }}
        />
        <button
          type="button"
          class="ot-btn"
          data-kind="primary"
          onClick={() => go(1)}
          disabled={index === cards.length - 1}
        >
          Next
          <Icon name="chevron-right" />
        </button>
      </div>
    </section>
  );
}
